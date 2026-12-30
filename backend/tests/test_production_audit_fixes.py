"""Unit tests verifying production audit fixes (rules, lifecycle email, auth, rate limit, EXIF)."""

import json
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.admin.schemas import RuleDefinition
from app.auth.dependencies import get_db
from app.auth.models import Session as UserSession
from app.auth.rate_limit import FailedLoginLimiter, SlidingWindowRateLimiter
from app.auth.security import hash_password
from app.automation.models import Notification, OutboxEvent
from app.automation.notifications import (
    NotificationKind,
    build_sla_escalated_notification,
    demo_email_sender,
    resolve_lifecycle_notification_emails,
)
from app.automation.service_auth import DEFAULT_DEMO_SERVICE_TOKEN, get_optional_db, token_manager
from app.evidence.storage import detect_content_type, sanitize_evidence_bytes
from app.incidents.models import Incident
from app.main import app
from app.models import Department, User
from app.rules.engine import evaluate_rule_version
from app.rules.models import RuleVersion

SERVICE_HEADERS = {"Authorization": f"Bearer {DEFAULT_DEMO_SERVICE_TOKEN}"}


def _sqlite_session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(UserSession, "load")
    def _tz_session(target, _ctx):
        if target.expires_at and target.expires_at.tzinfo is None:
            target.expires_at = target.expires_at.replace(tzinfo=UTC)
        if target.created_at and target.created_at.tzinfo is None:
            target.created_at = target.created_at.replace(tzinfo=UTC)

    @event.listens_for(Incident, "load")
    def _tz_incident(target, _ctx):
        if target.reported_at and target.reported_at.tzinfo is None:
            target.reported_at = target.reported_at.replace(tzinfo=UTC)
        if target.acknowledgment_deadline_at and target.acknowledgment_deadline_at.tzinfo is None:
            target.acknowledgment_deadline_at = target.acknowledgment_deadline_at.replace(
                tzinfo=UTC
            )

    with engine.connect() as conn:
        conn.connection.driver_connection.create_function(
            "jsonb_typeof",
            1,
            lambda value: "object" if isinstance(json.loads(value), dict) else "array",
        )
        Department.__table__.create(conn)
        User.__table__.create(conn)
        UserSession.__table__.create(conn)
        Incident.__table__.create(conn)
        OutboxEvent.__table__.create(conn)
        Notification.__table__.create(conn)
        conn.commit()
    return sessionmaker(bind=engine)


def test_failed_login_limiter_blocks_password_spraying_and_bounds_memory():
    now = [0.0]
    limiter = FailedLoginLimiter(
        max_failures=5,
        per_ip_max_failures=6,
        window_seconds=600,
        max_entries=3,
        clock=lambda: now[0],
    )
    # 1 IP spraying across 6 different emails should trigger IP-level block
    for i in range(6):
        limiter.record_failure(f"user{i}@example.com", "203.0.113.10")
    assert limiter.retry_after("fresh@example.com", "203.0.113.10") == 600
    assert limiter.retry_after("fresh@example.com", "203.0.113.11") is None
    # Bounded memory: internal dict does not exceed max_entries
    assert len(limiter._failures) <= 3


def test_sliding_window_action_rate_limiter_enforces_and_expires(monkeypatch):
    monkeypatch.delenv("CIM_DISABLE_ACTION_RATE_LIMIT", raising=False)
    now = [100.0]
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60, clock=lambda: now[0])
    assert limiter.consume("u1") is None
    assert limiter.consume("u1") is None
    wait = limiter.consume("u1")
    assert wait == 60
    now[0] = 161.0
    assert limiter.consume("u1") is None


def test_dynamic_rule_definition_accepts_custom_category():
    rule = RuleDefinition(
        rule_id="C01",
        category="facility_damage",
        condition={"damage_level": "severe"},
        severity="high",
        priority="p1",
        department="Cơ sở vật chất",
        reason="Hư hỏng nghiêm trọng cần xử lý ngay",
    )
    version = RuleVersion(version="campus-v2", rules=[rule.model_dump()], is_active=True)
    result = evaluate_rule_version("facility_damage", {"damage_level": "severe"}, version)
    assert result.rule_id == "C01"
    assert result.rule_version == "campus-v2"
    assert result.priority == "p1"
    assert result.triage_required is False


def test_jpeg_trailing_bytes_webp_and_exif_stripping():
    # Minimal JPEG with APP1 EXIF segment + COM segment + SOS + EOI + trailing bytes
    exif_segment = b"\xff\xe1" + (len(b"Exif\x00\x00GPS_SECRET") + 2).to_bytes(2, "big")
    exif_segment += b"Exif\x00\x00GPS_SECRET"
    com_segment = b"\xff\xfe" + (len(b"CameraComment") + 2).to_bytes(2, "big") + b"CameraComment"
    jfif_segment = b"\xff\xe0\x00\x07JFIF\x00"
    sos_and_eoi = b"\xff\xda\x00\x04\x01\x00\x11\x22\xff\xd9TRAILING_PHONE_META"
    raw_jpeg = b"\xff\xd8" + jfif_segment + exif_segment + com_segment + sos_and_eoi

    assert detect_content_type(raw_jpeg) == "image/jpeg"
    cleaned = sanitize_evidence_bytes("image/jpeg", raw_jpeg)
    assert cleaned.startswith(b"\xff\xd8")
    assert cleaned.endswith(b"\xff\xd9")
    assert b"GPS_SECRET" not in cleaned
    assert b"CameraComment" not in cleaned
    assert b"TRAILING_PHONE_META" not in cleaned
    assert b"JFIF" in cleaned

    webp = b"RIFF\x24\x00\x00\x00WEBPVP8 \x18\x00\x00\x00"
    assert detect_content_type(webp) == "image/webp"


def test_lifecycle_notification_emails_cover_reported_assigned_p1_and_sla():
    factory = _sqlite_session_factory()
    with factory() as db:
        dept = Department(id=uuid.uuid4(), name="Cơ sở vật chất")
        reporter = User(
            id=uuid.uuid4(),
            email="student@usth.edu.vn",
            display_name="Student",
            password_hash="hash",
            role="reporter",
            is_active=True,
        )
        handler = User(
            id=uuid.uuid4(),
            email="tech@usth.edu.vn",
            display_name="Tech",
            password_hash="hash",
            role="handler",
            department_id=dept.id,
            is_active=True,
        )
        manager = User(
            id=uuid.uuid4(),
            email="mgr@usth.edu.vn",
            display_name="Manager",
            password_hash="hash",
            role="department_manager",
            department_id=dept.id,
            is_active=True,
        )
        incident = Incident(
            id=uuid.uuid4(),
            reporter_id=reporter.id,
            category="water_leak",
            category_label="Rò nước",
            title="Rò nước gần tủ điện",
            description="Nước chảy mạnh gần tủ điện tầng 2 tòa A2.",
            building="Tòa nhà A2",
            answers={"leak_amount": "large", "near_electricity": "yes"},
            department_id=dept.id,
            assigned_handler_id=handler.id,
            priority="p1",
            severity="high",
            triage_required=False,
            reported_at=datetime.now(UTC),
            acknowledgment_deadline_at=datetime.now(UTC) + timedelta(minutes=15),
        )
        db.add_all([dept, reporter, handler, manager, incident])
        db.commit()

        reported_emails = resolve_lifecycle_notification_emails(
            db, event_type="incident.reported", incident=incident
        )
        assert {e.kind for e in reported_emails} == {
            NotificationKind.INCIDENT_REPORTED,
            NotificationKind.P1_ALERT,
        }
        assert {e.recipient_email for e in reported_emails} == {
            "student@usth.edu.vn",
            "mgr@usth.edu.vn",
        }

        assigned_emails = resolve_lifecycle_notification_emails(
            db, event_type="incident.assigned", incident=incident
        )
        assert len(assigned_emails) == 1
        assert assigned_emails[0].recipient_email == "tech@usth.edu.vn"
        assert assigned_emails[0].kind == NotificationKind.INCIDENT_ASSIGNED

        sla_emails = resolve_lifecycle_notification_emails(
            db, event_type="sla.escalated", incident=incident
        )
        assert {e.recipient_email for e in sla_emails} == {"mgr@usth.edu.vn", "tech@usth.edu.vn"}
        assert all(e.kind == NotificationKind.SLA_ESCALATED for e in sla_emails)

        sla_single = build_sla_escalated_notification(
            incident_id=incident.id,
            recipient_user_id=manager.id,
            recipient_email=manager.email,
            department_name=dept.name,
            priority="p1",
        )
        assert sla_single.kind == NotificationKind.SLA_ESCALATED


def test_change_password_and_session_management_flow():
    factory = _sqlite_session_factory()
    user_id = uuid.uuid4()
    with factory() as db:
        db.add(
            User(
                id=user_id,
                email="member@usth.edu.vn",
                display_name="Member",
                password_hash=hash_password("Initial-Pass-123!"),
                role="reporter",
                is_active=True,
            )
        )
        db.commit()

    def override_db():
        with factory() as s:
            yield s

    app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(app)
        login1 = client.post(
            "/api/v1/auth/login",
            json={"email": "member@usth.edu.vn", "password": "Initial-Pass-123!"},
        )
        assert login1.status_code == 200
        tok1 = login1.json()["access_token"]

        login2 = client.post(
            "/api/v1/auth/login",
            json={"email": "member@usth.edu.vn", "password": "Initial-Pass-123!"},
        )
        assert login2.status_code == 200
        tok2 = login2.json()["access_token"]

        # List sessions shows 2 active sessions
        sessions = client.get("/api/v1/auth/sessions", headers={"Authorization": f"Bearer {tok1}"})
        assert sessions.status_code == 200
        assert len(sessions.json()) == 2

        # Wrong current password rejected
        bad = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "wrong", "new_password": "New-Strong-Pass-456!"},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert bad.status_code == 401

        # Change password rotates current session and revokes the other session
        changed = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "Initial-Pass-123!", "new_password": "New-Strong-Pass-456!"},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert changed.status_code == 200
        new_tok = changed.json()["access_token"]
        assert new_tok != tok1

        # Old tok2 and old tok1 are invalid; new_tok works
        assert (
            client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok2}"}).status_code
            == 401
        )
        assert (
            client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok1}"}).status_code
            == 401
        )
        assert (
            client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {new_tok}"}
            ).status_code
            == 200
        )
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_internal_evaluate_dispatches_lifecycle_email_idempotently(monkeypatch):
    monkeypatch.delenv("CIM_SMTP_HOST", raising=False)
    token_manager.reset()
    demo_email_sender.clear()
    factory = _sqlite_session_factory()
    event_id = uuid.uuid4()
    with factory() as db:
        dept = Department(id=uuid.uuid4(), name="IT/Security")
        reporter = User(
            id=uuid.uuid4(),
            email="reporter@demo.invalid",
            display_name="Reporter",
            password_hash="h",
            role="reporter",
            is_active=True,
        )
        incident = Incident(
            id=uuid.uuid4(),
            reporter_id=reporter.id,
            category="phishing",
            title="Suspicious mail",
            description="Received suspicious link pretending to be university portal.",
            building="Online",
            answers={"interaction": "none", "channel": "email"},
            department_id=dept.id,
            priority="p3",
            severity="low",
            triage_required=False,
            rule_evaluation={"rule_id": "R08", "reason": "No interaction"},
            reported_at=datetime.now(UTC),
        )
        ev = OutboxEvent(
            id=event_id,
            event_type="incident.reported",
            incident_id=incident.id,
            request_id=uuid.uuid4(),
            occurred_at=datetime.now(UTC),
            payload={},
        )
        db.add_all([dept, reporter, incident, ev])
        db.commit()

    def override_opt_db():
        with factory() as s:
            yield s

    app.dependency_overrides[get_optional_db] = override_opt_db
    try:
        client = TestClient(app)
        r1 = client.post(
            f"/internal/events/{event_id}/evaluate",
            json={"run_id": "run-1"},
            headers=SERVICE_HEADERS,
        )
        assert r1.status_code == 200, r1.text
        r2 = client.post(
            f"/internal/events/{event_id}/evaluate",
            json={"run_id": "run-2"},
            headers=SERVICE_HEADERS,
        )
        assert r2.status_code == 200, r2.text
        assert len(demo_email_sender.sent_emails) == 1
        assert demo_email_sender.sent_emails[0].recipient_email == "reporter@demo.invalid"
    finally:
        app.dependency_overrides.pop(get_optional_db, None)
        demo_email_sender.clear()
