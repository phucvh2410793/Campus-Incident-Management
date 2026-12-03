"""N5 W12 final regression suite: Automation, Email, SLA job, Workflow export & Secrets check.

Acceptance criteria (W12 · 28/12/2026–03/01/2027):
- Regression of automation/outbox, email notifications, and scheduled SLA job.
- T13–T15 green end-to-end (real FastAPI + OutboxWorkerStub + WebhookDispatcher + HTTP webhook).
- Clean workflow exports in ``workflows/*.json`` with no runtime metadata or embedded credentials.
- Handover deliverables and sample ``.env.example`` templates contain zero real secrets.
"""

from __future__ import annotations

import importlib.util
import json
import socket
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.models import Session as UserSession
from app.auth.seed_demo import DEMO_DEPARTMENTS
from app.automation.fixtures import SAMPLE_REQUEST_ID
from app.automation.models import Notification, OutboxEvent
from app.automation.notifications import (
    DemoEmailSender,
    NotificationEmail,
    NotificationKind,
    NotificationSecurityError,
    build_assigned_notification,
    build_p1_alert_notification,
    build_public_state_notification,
    build_reported_notification,
    dispatch_notification_task,
    validate_notification_safety,
)
from app.automation.publisher import (
    InMemoryEventPublisher,
    OutboxEventPublisher,
    set_event_publisher,
)
from app.automation.repository import OutboxRepository
from app.automation.router import _IN_MEMORY_EVALUATIONS, _IN_MEMORY_NOTIFICATIONS_STORE
from app.automation.run_worker import main as worker_cli_main
from app.automation.schemas import EventEnvelope, EventType
from app.automation.service_auth import (
    DEFAULT_DEMO_SERVICE_TOKEN,
    clear_test_user_tokens,
    get_optional_db,
    hash_service_token,
    token_manager,
)
from app.automation.webhook import WebhookDispatcher, sanitize_error_message
from app.automation.worker import OutboxWorkerStub
from app.incidents.models import Incident
from app.main import app
from app.models import Department, User
from app.sla.models import Escalation

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_WEBHOOK_SECRET = "w12-regression-hmac-secret-7a4c"
SERVICE_HEADERS = {"Authorization": f"Bearer {DEFAULT_DEMO_SERVICE_TOKEN}"}


def _load_handover_module():
    script_path = REPO_ROOT / "scripts" / "verify-n5-handover.py"
    spec = importlib.util.spec_from_file_location("verify_n5_handover", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _get_unused_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(autouse=True)
def isolated_configuration(monkeypatch):
    monkeypatch.setenv("CIM_WEBHOOK_HMAC_SECRET", TEST_WEBHOOK_SECRET)
    monkeypatch.delenv("CIM_WEBHOOK_HMAC_SECRETS_ROTATION", raising=False)
    monkeypatch.delenv("CIM_INTERNAL_SERVICE_BEARER_TOKENS", raising=False)
    monkeypatch.delenv("CIM_INTERNAL_SERVICE_TOKEN_HASHES", raising=False)

    token_manager.reset()
    clear_test_user_tokens()
    _IN_MEMORY_EVALUATIONS.clear()
    _IN_MEMORY_NOTIFICATIONS_STORE.clear()
    set_event_publisher(InMemoryEventPublisher())
    yield
    token_manager.reset()
    clear_test_user_tokens()
    _IN_MEMORY_EVALUATIONS.clear()
    _IN_MEMORY_NOTIFICATIONS_STORE.clear()


@pytest.fixture
def test_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(Incident, "load")
    def _incident_tz_load(target, _context):
        if target.reported_at and target.reported_at.tzinfo is None:
            target.reported_at = target.reported_at.replace(tzinfo=UTC)
        if target.acknowledgment_deadline_at and target.acknowledgment_deadline_at.tzinfo is None:
            target.acknowledgment_deadline_at = target.acknowledgment_deadline_at.replace(
                tzinfo=UTC
            )

    @event.listens_for(Escalation, "load")
    def _escalation_tz_load(target, _context):
        if target.deadline_at and target.deadline_at.tzinfo is None:
            target.deadline_at = target.deadline_at.replace(tzinfo=UTC)
        if target.escalated_at and target.escalated_at.tzinfo is None:
            target.escalated_at = target.escalated_at.replace(tzinfo=UTC)

    with engine.connect() as conn:
        conn.connection.driver_connection.create_function(
            "jsonb_typeof",
            1,
            lambda val: "object" if isinstance(json.loads(val), dict) else "array",
        )
        Department.__table__.create(conn)
        User.__table__.create(conn)
        Incident.__table__.create(conn)
        Escalation.__table__.create(conn)
        Notification.__table__.create(conn)
        OutboxEvent.__table__.create(conn)
        UserSession.__table__.create(conn)
        conn.commit()

    yield engine

    with engine.connect() as conn:
        UserSession.__table__.drop(conn)
        OutboxEvent.__table__.drop(conn)
        Notification.__table__.drop(conn)
        Escalation.__table__.drop(conn)
        Incident.__table__.drop(conn)
        User.__table__.drop(conn)
        Department.__table__.drop(conn)
        conn.commit()


@pytest.fixture
def session_factory(test_engine):
    return sessionmaker(bind=test_engine)


@pytest.fixture
def db_session(session_factory):
    with session_factory() as session:
        for did, name in DEMO_DEPARTMENTS:
            session.add(Department(id=did, name=name))
        reporter_id = uuid.UUID("10000000-0000-4000-8000-000000000001")
        handler_id = uuid.UUID("10000000-0000-4000-8000-000000000002")
        manager_id = uuid.UUID("10000000-0000-4000-8000-000000000003")
        session.add_all(
            [
                User(
                    id=reporter_id,
                    email="reporter@demo.invalid",
                    display_name="Demo Reporter",
                    role="reporter",
                    password_hash="demo_hash",
                ),
                User(
                    id=handler_id,
                    email="handler@demo.invalid",
                    display_name="Demo Handler",
                    role="handler",
                    password_hash="demo_hash",
                ),
                User(
                    id=manager_id,
                    email="manager@demo.invalid",
                    display_name="Demo Manager",
                    role="department_manager",
                    password_hash="demo_hash",
                ),
            ]
        )
        session.commit()
        yield session


@pytest.fixture
def client(session_factory, db_session):
    def override_get_optional_db():
        with session_factory() as db:
            yield db

    app.dependency_overrides[get_optional_db] = override_get_optional_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_optional_db, None)


# ===========================================================================
# 1. T13-T15 End-to-End Regression (Real HTTP Webhook + Dispatcher + Backend)
# ===========================================================================


def _start_n8n_emulator(
    client: TestClient,
    *,
    port: int = 0,
) -> tuple[ThreadingHTTPServer, list[dict]]:
    """Spin up an HTTP server acting as n8n's event-processor workflow."""
    deliveries: list[dict] = []

    class N8nHandler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length)
            inbound_headers = {k.lower(): v for k, v in self.headers.items()}
            run_id = f"w12-run-{len(deliveries) + 1}"

            verify = client.post(
                "/internal/webhooks/verify",
                content=raw_body,
                headers={**inbound_headers, **SERVICE_HEADERS},
            )
            if verify.status_code != 200:
                body = json.dumps({"status": "rejected", "run_id": run_id}).encode("utf-8")
                self.send_response(verify.status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            payload = json.loads(raw_body.decode("utf-8"))
            event_id = payload["event_id"]
            dup_check = client.get(f"/internal/events/{event_id}", headers=SERVICE_HEADERS)
            if dup_check.status_code == 200 and dup_check.json()["status"] == "done":
                deliveries.append({"event_id": event_id, "duplicate": True, "run_id": run_id})
                body = json.dumps(
                    {"status": "duplicate", "duplicate": True, "run_id": run_id}
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            ev_resp = client.post(
                f"/internal/events/{event_id}/evaluate",
                json={"run_id": run_id},
                headers=SERVICE_HEADERS,
            )
            assert ev_resp.status_code == 200, ev_resp.text
            client.post(
                f"/internal/events/{event_id}/complete",
                json={"run_id": run_id, "status": "done"},
                headers=SERVICE_HEADERS,
            )
            deliveries.append({"event_id": event_id, "duplicate": False, "run_id": run_id})
            body = json.dumps({"status": "processed", "duplicate": False, "run_id": run_id}).encode(
                "utf-8"
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), N8nHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, deliveries


def test_w12_regression_t14_then_t13_full_pipeline(
    client: TestClient,
    db_session: Session,
    session_factory,
):
    """T14 + T13: n8n down preserves incident/outbox, recovery evaluates once, replay skips."""
    reporter_id = uuid.UUID("10000000-0000-4000-8000-000000000001")
    now = datetime.now(UTC)

    incident = Incident(
        reporter_id=reporter_id,
        category="electrical_hazard",
        title="Sparking outlet in Hall B",
        description="Visible sparks coming from lecture hall wall socket.",
        building="Hall B",
        answers={"smoke_or_sparks": "yes"},
        reported_at=now,
        status="reported",
    )
    db_session.add(incident)
    db_session.flush()

    envelope = OutboxEventPublisher(db_session).create_and_publish(
        event_type=EventType.INCIDENT_REPORTED,
        incident_id=incident.id,
        request_id=SAMPLE_REQUEST_ID,
    )
    db_session.commit()
    event_id = envelope.event_id

    # 1. T14: n8n port is closed -> real ConnectionError, event queued for retry
    closed_port = _get_unused_port()
    webhook_url = f"http://127.0.0.1:{closed_port}/webhook/events"
    dispatcher = WebhookDispatcher(url=webhook_url, timeout_seconds=2)
    worker = OutboxWorkerStub(session_factory=session_factory, dispatcher=dispatcher)

    down_cycle = worker.run_cycle()
    assert down_cycle.claimed == 1
    assert down_cycle.failed == 1
    assert down_cycle.processed == 0

    with session_factory() as check_db:
        ev = OutboxRepository(check_db).get_event(event_id)
        assert ev is not None
        assert ev.status == "pending"
        assert ev.attempt_count == 1
        assert ev.next_attempt_at is not None
        ev.next_attempt_at = now - timedelta(seconds=1)
        check_db.commit()

    # 2. n8n comes back online on a real port -> worker signs, verifies, evaluates & completes
    server, deliveries = _start_n8n_emulator(client)
    try:
        live_url = f"http://127.0.0.1:{server.server_address[1]}/webhook/events"
        live_dispatcher = WebhookDispatcher(url=live_url, timeout_seconds=5)
        live_worker = OutboxWorkerStub(
            session_factory=session_factory,
            dispatcher=live_dispatcher,
        )
        ok_cycle = live_worker.run_cycle()
        assert ok_cycle.claimed == 1
        assert ok_cycle.processed == 1
        assert len(deliveries) == 1
        assert deliveries[0]["duplicate"] is False

        # Verify real N3 rule evaluation persisted cleanly on Incident
        with session_factory() as check_db:
            updated_inc = check_db.get(Incident, incident.id)
            assert updated_inc is not None
            assert updated_inc.priority == "p1"
            assert updated_inc.severity == "critical"
            assert updated_inc.version == 1
            done_ev = OutboxRepository(check_db).get_event(event_id)
            assert done_ev is not None
            assert done_ev.status == "done"

        # 3. T13: Replay signed event directly to webhook -> detected as duplicate, no mutation
        with session_factory() as check_db:
            done_ev = OutboxRepository(check_db).get_event(event_id)
            assert done_ev is not None
            replay_res = live_dispatcher.dispatch(done_ev)
        assert replay_res.success is True
        assert len(deliveries) == 2
        assert deliveries[1]["duplicate"] is True

        with session_factory() as check_db:
            rechecked_inc = check_db.get(Incident, incident.id)
            assert rechecked_inc is not None
            assert rechecked_inc.version == 1
    finally:
        server.shutdown()
        server.server_close()


def test_w12_regression_t15_dlq_uncertain_and_secret_redaction(
    client: TestClient,
    db_session: Session,
    session_factory,
    monkeypatch,
    capsys,
):
    """T15 regression: 4xx/5xx DLQ, uncertain invariant, mandatory reason, secret redaction."""
    monkeypatch.setattr("app.automation.run_worker.SessionLocal", session_factory)

    # 1. Error sanitization redacts HMAC secret, service bearer token, and URL credentials
    leaked_msg = (
        f"POST https://ops:superpass@n8n.local/hook?token=abc123 "
        f"Authorization: Bearer live-bearer-token-9988 "
        f"failed with {TEST_WEBHOOK_SECRET} and {DEFAULT_DEMO_SERVICE_TOKEN}"
    )
    redacted = sanitize_error_message(leaked_msg)
    assert TEST_WEBHOOK_SECRET not in redacted
    assert DEFAULT_DEMO_SERVICE_TOKEN not in redacted
    assert "live-bearer-token-9988" not in redacted
    assert "superpass" not in redacted
    assert "abc123" not in redacted
    assert "Bearer ***" in redacted

    # 2. Permanent 4xx webhook failure sends event straight to dead-letter (attempt_count=1)
    class Reject422Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            body = b'{"error":"invalid_envelope"}'
            self.send_response(422)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    reject_server = ThreadingHTTPServer(("127.0.0.1", 0), Reject422Handler)
    reject_thread = threading.Thread(target=reject_server.serve_forever, daemon=True)
    reject_thread.start()
    try:
        ev_id = uuid.uuid4()
        OutboxRepository(db_session).save_event(
            EventEnvelope(
                event_id=ev_id,
                event_type=EventType.INCIDENT_REPORTED,
                incident_id=uuid.uuid4(),
                request_id=SAMPLE_REQUEST_ID,
            )
        )
        db_session.commit()

        dispatcher = WebhookDispatcher(
            url=f"http://127.0.0.1:{reject_server.server_address[1]}/webhook/events"
        )
        worker = OutboxWorkerStub(session_factory=session_factory, dispatcher=dispatcher)
        cycle = worker.run_cycle()
        assert cycle.dead_lettered == 1

        failed_resp = client.get("/internal/events/failed", headers=SERVICE_HEADERS)
        assert failed_resp.status_code == 200
        failed_item = next(
            (item for item in failed_resp.json()["items"] if item["event_id"] == str(ev_id)),
            None,
        )
        assert failed_item is not None
        assert "HTTP 422" in (failed_item["error_message"] or "")
    finally:
        reject_server.shutdown()
        reject_server.server_close()
        reject_thread.join(timeout=5)

    # 3. Uncertain email notification cannot be auto-resent and requires reason for admin retry
    notif_event_id = uuid.uuid4()
    handler_id = uuid.UUID("10000000-0000-4000-8000-000000000002")
    email = build_assigned_notification(
        incident_id=uuid.uuid4(),
        handler_user_id=handler_id,
        handler_email="handler@demo.invalid",
    )
    sender = DemoEmailSender()
    sender.set_next_outcome("uncertain", error_message="SMTP timeout after DATA")
    notif, _, was_sent = dispatch_notification_task(
        db=db_session, event_id=notif_event_id, email=email, sender=sender
    )
    db_session.commit()
    assert was_sent is True
    assert notif.status == "uncertain"

    # Re-dispatch automatically -> skipped (0 emails sent)
    _, _, was_sent_again = dispatch_notification_task(
        db=db_session, event_id=notif_event_id, email=email, sender=sender
    )
    assert was_sent_again is False
    assert len(sender.sent_emails) == 0

    # Summary endpoint reflects both dead-letter event and uncertain notification
    summary = client.get("/internal/dead-letter/summary", headers=SERVICE_HEADERS).json()
    assert summary["failed_events_count"] >= 1
    assert summary["uncertain_notifications_count"] >= 1

    # CLI retry without reason rejected, with reason accepted and sanitized
    assert worker_cli_main(["--retry-event", str(ev_id)]) == 1
    assert (
        worker_cli_main(
            ["--retry-event", str(ev_id), "--reason", f"Verified fix Bearer {TEST_WEBHOOK_SECRET}"]
        )
        == 0
    )
    with session_factory() as check_db:
        requeued = OutboxRepository(check_db).get_event(ev_id)
        assert requeued is not None
        assert requeued.status == "pending"
        assert TEST_WEBHOOK_SECRET not in (requeued.error_message or "")
    _ = capsys.readouterr()


# ===========================================================================
# 2. Scheduled SLA Job Regression (T10-T12 + Idempotency)
# ===========================================================================


def test_w12_regression_sla_job_across_states(
    client: TestClient,
    db_session: Session,
    session_factory,
    monkeypatch,
):
    """SLA job escalates overdue unacknowledged incidents once, skips acked/resolved/within-SLA."""
    monkeypatch.setattr("app.automation.run_worker.SessionLocal", session_factory)
    reporter_id = uuid.UUID("10000000-0000-4000-8000-000000000001")
    now = datetime.now(UTC)

    overdue_p1 = Incident(
        reporter_id=reporter_id,
        category="electrical_hazard",
        title="Overdue P1 incident",
        description="Unacknowledged P1 incident past SLA deadline.",
        building="Block A",
        answers={"smoke_or_sparks": "yes"},
        reported_at=now - timedelta(minutes=45),
        priority="p1",
        severity="critical",
        status="reported",
        acknowledgment_deadline_at=now - timedelta(minutes=30),
        escalation_level=0,
    )
    acked_p1 = Incident(
        reporter_id=reporter_id,
        category="electrical_hazard",
        title="Acknowledged P1 incident",
        description="Already acknowledged before escalation check ran.",
        building="Block B",
        answers={"smoke_or_sparks": "yes"},
        reported_at=now - timedelta(minutes=45),
        priority="p1",
        severity="critical",
        status="in_progress",
        acknowledged_at=now - timedelta(minutes=40),
        acknowledgment_deadline_at=now - timedelta(minutes=30),
        escalation_level=0,
    )
    within_sla_p2 = Incident(
        reporter_id=reporter_id,
        category="water_leak",
        title="Within SLA P2 incident",
        description="Water leak still safely within acknowledgment window.",
        building="Block C",
        answers={"leak_amount": "large", "near_electricity": "no"},
        reported_at=now - timedelta(minutes=10),
        priority="p2",
        severity="medium",
        status="assigned",
        acknowledgment_deadline_at=now + timedelta(minutes=50),
        escalation_level=0,
    )
    db_session.add_all([overdue_p1, acked_p1, within_sla_p2])
    db_session.commit()

    # 1. API SLA check escalates strictly the overdue unacknowledged incident
    res1 = client.post("/internal/sla/check", headers=SERVICE_HEADERS)
    assert res1.status_code == 200
    assert res1.json()["escalations_created"] == 1

    # 2. Second API SLA check + CLI --check-sla must create 0 duplicate escalations
    res2 = client.post("/internal/sla/check", headers=SERVICE_HEADERS)
    assert res2.status_code == 200
    assert res2.json()["escalations_created"] == 0
    assert worker_cli_main(["--check-sla"]) == 0

    with session_factory() as check_db:
        esc_rows = check_db.query(Escalation).all()
        assert len(esc_rows) == 1
        assert esc_rows[0].incident_id == overdue_p1.id
        assert esc_rows[0].level == 1

        sla_events = (
            check_db.query(OutboxEvent)
            .filter(OutboxEvent.event_type == EventType.SLA_ESCALATED)
            .all()
        )
        assert len(sla_events) == 1


# ===========================================================================
# 3. Email Content Safety & Service Security Regression
# ===========================================================================


def test_w12_regression_email_safety_and_service_bearer(client: TestClient, db_session: Session):
    """Verify email scenarios, expanded secret/CRLF guards, and service vs user token policy."""
    inc_id = uuid.uuid4()
    rep_id = uuid.UUID("10000000-0000-4000-8000-000000000001")
    han_id = uuid.UUID("10000000-0000-4000-8000-000000000002")
    mgr_id = uuid.UUID("10000000-0000-4000-8000-000000000003")

    # Valid emails across all scenarios pass safety validation
    build_reported_notification(inc_id, rep_id, "reporter@demo.invalid")
    build_assigned_notification(inc_id, han_id, "handler@demo.invalid", department_name="IT")
    build_p1_alert_notification(inc_id, mgr_id, "manager@demo.invalid", reason="Urgent P1")
    build_public_state_notification(
        inc_id, rep_id, "reporter@demo.invalid", "resolved", resolution_summary="Fixed pipe."
    )

    # Expanded safety checks: CRLF injection, N8N_ENCRYPTION_KEY, private key, DB DSN
    for bad_text in (
        "Leaked N8N_ENCRYPTION_KEY=abc",
        "-----BEGIN " + "RSA PRIVATE KEY-----",
        "postgresql+psycopg://campus:secretpass@postgres:5432/cim",
        "CIM_INTERNAL_SERVICE_BEARER_TOKENS=tok123",
    ):
        leaky = NotificationEmail(
            recipient_user_id=rep_id,
            recipient_email="reporter@demo.invalid",
            subject="Incident update",
            body_text=bad_text,
            link=f"http://localhost:5173/incidents/{inc_id}",
            kind=NotificationKind.INCIDENT_REPORTED,
            incident_id=inc_id,
        )
        with pytest.raises(NotificationSecurityError):
            validate_notification_safety(leaky)

    crlf_email = NotificationEmail(
        recipient_user_id=rep_id,
        recipient_email="reporter@demo.invalid\r\nBcc: attacker@evil.invalid",
        subject="Normal subject",
        body_text="Safe body",
        link=f"http://localhost:5173/incidents/{inc_id}",
        kind=NotificationKind.INCIDENT_REPORTED,
        incident_id=inc_id,
    )
    with pytest.raises(NotificationSecurityError, match="newline"):
        validate_notification_safety(crlf_email)

    # User session token MUST be rejected with 403 on /internal/*
    user_token = "user-session-token-w12-regression"
    db_session.add(
        UserSession(
            id=uuid.uuid4(),
            user_id=rep_id,
            token_hash=hash_service_token(user_token),
            expires_at=datetime.now(UTC) + timedelta(hours=2),
        )
    )
    db_session.commit()

    forbidden = client.post(
        "/internal/sla/check",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert forbidden.status_code == 403

    # Also test rotation of service token works while default can be overridden by env
    raw_secret_token = "w12-rotated-service-token-9999"
    token_manager.register_service_token(raw_secret_token)
    ok_rotated = client.get(
        "/internal/dead-letter/summary",
        headers={"Authorization": f"Bearer {raw_secret_token}"},
    )
    assert ok_rotated.status_code == 200


# ===========================================================================
# 4. Workflow Export & Handover Secrets Hygiene Verification (W12 Deliverable)
# ===========================================================================


def test_w12_workflow_exports_and_handover_secrets_clean():
    """Verify all exported workflows and sample handover files contain no real credentials."""
    handover = _load_handover_module()
    assert handover.verify_workflow_exports(REPO_ROOT) == []
    assert handover.audit_handover_secrets(REPO_ROOT) == []
    assert handover.main() == 0


def test_w12_handover_audit_catches_real_credentials_and_active_exports(tmp_path: Path):
    """Negative test ensuring handover verifier catches real tokens or dirty workflow exports."""
    handover = _load_handover_module()

    # Copy minimal clean layout into tmp_path
    wf_dir = tmp_path / "workflows"
    wf_dir.mkdir(parents=True)
    for wf_path in (REPO_ROOT / "workflows").glob("*.json"):
        (wf_dir / wf_path.name).write_text(wf_path.read_text(encoding="utf-8"), encoding="utf-8")

    # Dirty 1: workflow marked active=True with embedded Authorization header
    dirty_sla = json.loads((wf_dir / "sla-check.json").read_text(encoding="utf-8"))
    dirty_sla["active"] = True
    dirty_sla["meta"] = {"instanceId": "real-instance-id-123"}
    (wf_dir / "sla-check.json").write_text(json.dumps(dirty_sla), encoding="utf-8")

    wf_errors = handover.verify_workflow_exports(tmp_path)
    assert any("active=false" in err for err in wf_errors)
    assert any("runtime export key 'meta'" in err for err in wf_errors)

    # Dirty 2: .env.example containing a non-placeholder password
    (tmp_path / ".env.example").write_text(
        "POSTGRES_PASSWORD=MyRealProductionPassword123\n"
        "N8N_ENCRYPTION_KEY=replace-with-random-hex\n",
        encoding="utf-8",
    )
    (tmp_path / "backend" / "app" / "automation").mkdir(parents=True)
    (tmp_path / "scripts").mkdir(parents=True)
    (tmp_path / "docs").mkdir(parents=True)
    (wf_dir / "events").mkdir(parents=True)

    # Dirty 3: leaked JWT literal in an N5 doc
    (tmp_path / "docs" / "n5-leaky.md").write_text(
        "Token: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
        "eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c\n",
        encoding="utf-8",
    )

    secret_errors = handover.audit_handover_secrets(tmp_path)
    assert any("POSTGRES_PASSWORD must use a placeholder" in err for err in secret_errors)
    assert any("JWT token literal" in err for err in secret_errors)


def test_w12_timing_clock_skew_boundary_remains_exact(client: TestClient):
    """Ensure signed webhook verification enforces exact +/- 300s clock skew window."""
    event_id = uuid.uuid4()
    raw_body = b'{"ping":"w12"}'
    now_ts = int(time.time())

    from app.automation.security import build_webhook_headers

    ok_headers = build_webhook_headers(event_id, raw_body, TEST_WEBHOOK_SECRET, timestamp=now_ts)
    assert (
        client.post(
            "/internal/webhooks/verify",
            content=raw_body,
            headers={**SERVICE_HEADERS, **ok_headers},
        ).status_code
        == 200
    )

    expired_headers = build_webhook_headers(
        event_id, raw_body, TEST_WEBHOOK_SECRET, timestamp=now_ts - 301
    )
    assert (
        client.post(
            "/internal/webhooks/verify",
            content=raw_body,
            headers={**SERVICE_HEADERS, **expired_headers},
        ).status_code
        == 401
    )


def test_public_state_event_replay_does_not_reclassify_or_resend(client, db_session):
    from app.automation.notifications import demo_email_sender
    from app.workflow.service import publish_public_state

    incident = Incident(
        reporter_id=uuid.UUID("10000000-0000-4000-8000-000000000001"),
        category="water_leak",
        title="Public status test",
        description="Public status regression test description",
        building="Hall B",
        answers={},
        reported_at=datetime.now(UTC),
        status="resolved",
        priority="p3",
        triage_required=False,
    )
    db_session.add(incident)
    db_session.flush()
    publish_public_state(db_session, incident, SAMPLE_REQUEST_ID, datetime.now(UTC))
    db_session.commit()
    record = db_session.query(OutboxEvent).filter_by(incident_id=incident.id).one()
    demo_email_sender.clear()
    for _ in range(2):
        response = client.post(
            f"/internal/events/{record.id}/evaluate",
            json={"run_id": "public-state-test"},
            headers=SERVICE_HEADERS,
        )
        assert response.status_code == 200, response.text
    assert len(demo_email_sender.sent_emails) == 1
    assert demo_email_sender.sent_emails[0].recipient_email == "reporter@demo.invalid"
    db_session.refresh(incident)
    assert incident.priority == "p3" and incident.status == "resolved"


def test_smtp_capture_receives_one_message_on_event_replay(monkeypatch, client, db_session):
    from socketserver import StreamRequestHandler, ThreadingTCPServer

    from app.workflow.service import publish_public_state

    captured = []

    class SmtpCapture(StreamRequestHandler):
        def handle(self):
            self.wfile.write(b"220 localhost test SMTP\r\n")
            while line := self.rfile.readline():
                if line.upper().startswith(b"DATA"):
                    self.wfile.write(b"354 send message\r\n")
                    data = []
                    while (part := self.rfile.readline()) not in (b".\r\n", b""):
                        data.append(part)
                    captured.append(b"".join(data))
                    self.wfile.write(b"250 accepted\r\n")
                elif line.upper().startswith(b"QUIT"):
                    self.wfile.write(b"221 bye\r\n")
                    break
                else:
                    self.wfile.write(b"250 OK\r\n")

    server = ThreadingTCPServer(("127.0.0.1", 0), SmtpCapture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("CIM_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("CIM_SMTP_PORT", str(server.server_address[1]))
    try:
        incident = Incident(
            reporter_id=uuid.UUID("10000000-0000-4000-8000-000000000001"),
            category="water_leak",
            title="SMTP public state test",
            description="SMTP capture regression description",
            building="Hall B",
            answers={},
            reported_at=datetime.now(UTC),
            status="closed",
            priority="p3",
            triage_required=False,
        )
        db_session.add(incident)
        db_session.flush()
        publish_public_state(db_session, incident, SAMPLE_REQUEST_ID, datetime.now(UTC))
        db_session.commit()
        record = db_session.query(OutboxEvent).filter_by(incident_id=incident.id).one()
        for _ in range(2):
            response = client.post(
                f"/internal/events/{record.id}/evaluate",
                json={"run_id": "smtp-test"},
                headers=SERVICE_HEADERS,
            )
            assert response.status_code == 200, response.text
        assert len(captured) == 1
        assert b"reporter@demo.invalid" in captured[0]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_handover_rejects_tracked_runtime_env(tmp_path):
    import subprocess

    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)
    (tmp_path / ".env").write_text("LOCAL_ONLY=example")
    subprocess.run(["git", "add", ".env"], cwd=tmp_path, check=True)
    errors = _load_handover_module().audit_handover_secrets(tmp_path)
    assert any("tracked in Git: .env" in error for error in errors)


def test_dispatch_exception_log_redacts_bearer(caplog):
    from types import SimpleNamespace

    def fail(_event):
        raise RuntimeError("Authorization: Bearer private-log-token")

    worker = OutboxWorkerStub(session_factory=lambda: None, dispatcher=fail)
    result = worker._dispatch(SimpleNamespace(id=uuid.uuid4()))
    assert not result.success
    assert "private-log-token" not in caplog.text
    assert "private-log-token" not in result.error_message
