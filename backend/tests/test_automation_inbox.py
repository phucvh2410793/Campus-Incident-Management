"""N5-NC9 tests: Personal web inbox, event mapping fixtures, dedupe, email decoupling, and RBAC.

Covers:
1. Inbox DTO, recipient, and event mapping contract + JSON fixtures.
2. Personal inbox list/keyset cursor pagination, unread_count, mark read, and mark all read.
3. Cross-user access blocking (strictly scoped to authenticated user).
4. Retry/replay deduplication by (event_id, recipient_user_id).
5. Decoupling inbox read state from email delivery status (sent/failed/uncertain).
6. Live deep-link permission verification (including after handler reassignment).
7. Strict privacy/safety guard (no evidence, attachments, internal notes, private text, or secrets).
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.dependencies import get_db
from app.auth.models import Session as UserSession
from app.auth.security import hash_session_token
from app.auth.seed_demo import DEMO_DEPARTMENTS
from app.automation.fixtures import (
    SAMPLE_ADMIN_USER_ID,
    SAMPLE_HANDLER_USER_ID,
    SAMPLE_MANAGER_USER_ID,
    SAMPLE_REPORTER_USER_ID,
    SAMPLE_REQUEST_ID,
    SAMPLE_TRIAGE_MANAGER_USER_ID,
    get_fixture_commented_event,
    get_fixture_inbox_dtos,
    get_fixture_inbox_mappings,
    get_fixture_state_changed_event,
    get_fixture_supplemented_event,
)
from app.automation.inbox import (
    InboxRepository,
    InboxSecurityError,
    InboxService,
    build_inbox_notification_payload,
    validate_inbox_safety,
)
from app.automation.models import InboxNotification, Notification, OutboxEvent
from app.automation.notifications import DemoEmailSender, dispatch_notification_task
from app.automation.publisher import OutboxEventPublisher
from app.automation.schemas import (
    EventEnvelope,
    EventType,
    InboxNotificationKind,
)
from app.automation.service_auth import (
    DEFAULT_DEMO_SERVICE_TOKEN,
    clear_test_user_tokens,
    get_optional_db,
    token_manager,
)
from app.incidents.models import Incident
from app.main import app
from app.models import Department, User
from app.workflow.service import publish_public_state

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_HEADERS = {"Authorization": f"Bearer {DEFAULT_DEMO_SERVICE_TOKEN}"}

DEPT_FACILITIES_ID = DEMO_DEPARTMENTS[0][0]
DEPT_ELECTRICAL_ID = DEMO_DEPARTMENTS[1][0]
DEPT_TRIAGE_ID = DEMO_DEPARTMENTS[3][0]
OTHER_HANDLER_ID = uuid.UUID("10000000-0000-4000-8000-000000000099")


@pytest.fixture(autouse=True)
def isolated_auth():
    token_manager.reset()
    clear_test_user_tokens()
    yield
    token_manager.reset()
    clear_test_user_tokens()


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

    with engine.connect() as conn:
        conn.connection.driver_connection.create_function(
            "jsonb_typeof",
            1,
            lambda val: "object" if isinstance(json.loads(val), dict) else "array",
        )
        Department.__table__.create(conn)
        User.__table__.create(conn)
        Incident.__table__.create(conn)
        OutboxEvent.__table__.create(conn)
        Notification.__table__.create(conn)
        InboxNotification.__table__.create(conn)
        UserSession.__table__.create(conn)
        conn.commit()

    yield engine

    with engine.connect() as conn:
        UserSession.__table__.drop(conn)
        InboxNotification.__table__.drop(conn)
        Notification.__table__.drop(conn)
        OutboxEvent.__table__.drop(conn)
        Incident.__table__.drop(conn)
        User.__table__.drop(conn)
        Department.__table__.drop(conn)
        conn.commit()


@pytest.fixture
def session_factory(test_engine):
    return sessionmaker(bind=test_engine, expire_on_commit=False)


@pytest.fixture
def db_session(session_factory):
    with session_factory() as session:
        for did, name in DEMO_DEPARTMENTS:
            session.add(Department(id=did, name=name))
        session.add_all(
            [
                User(
                    id=SAMPLE_REPORTER_USER_ID,
                    email="reporter@demo.invalid",
                    display_name="Demo Reporter",
                    role="reporter",
                    password_hash="demo_hash",
                    is_active=True,
                ),
                User(
                    id=SAMPLE_HANDLER_USER_ID,
                    email="handler@demo.invalid",
                    display_name="Demo Handler",
                    role="handler",
                    department_id=DEPT_FACILITIES_ID,
                    password_hash="demo_hash",
                    is_active=True,
                ),
                User(
                    id=OTHER_HANDLER_ID,
                    email="handler2@demo.invalid",
                    display_name="Second Handler",
                    role="handler",
                    department_id=DEPT_FACILITIES_ID,
                    password_hash="demo_hash",
                    is_active=True,
                ),
                User(
                    id=SAMPLE_MANAGER_USER_ID,
                    email="manager@demo.invalid",
                    display_name="Demo Manager",
                    role="department_manager",
                    department_id=DEPT_ELECTRICAL_ID,
                    password_hash="demo_hash",
                    is_active=True,
                ),
                User(
                    id=SAMPLE_ADMIN_USER_ID,
                    email="admin@demo.invalid",
                    display_name="Demo Admin",
                    role="administrator",
                    password_hash="demo_hash",
                    is_active=True,
                ),
                User(
                    id=SAMPLE_TRIAGE_MANAGER_USER_ID,
                    email="triage.manager@demo.invalid",
                    display_name="Demo Triage Manager",
                    role="department_manager",
                    department_id=DEPT_TRIAGE_ID,
                    password_hash="demo_hash",
                    is_active=True,
                ),
            ]
        )
        session.commit()
        yield session


@pytest.fixture
def client(session_factory, db_session):
    def override_db():
        with session_factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_optional_db] = override_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_optional_db, None)


def _issue_user_headers(db_session: Session, user_id: uuid.UUID) -> dict[str, str]:
    raw_token = f"inbox-test-token-{user_id}-{uuid.uuid4().hex[:8]}"
    db_session.add(
        UserSession(
            id=uuid.uuid4(),
            user_id=user_id,
            token_hash=hash_session_token(raw_token),
            expires_at=datetime.now(UTC) + timedelta(hours=4),
        )
    )
    db_session.commit()
    return {"Authorization": f"Bearer {raw_token}"}


def _make_incident(
    db_session: Session,
    *,
    department_id: uuid.UUID | None = DEPT_FACILITIES_ID,
    assigned_handler_id: uuid.UUID | None = None,
    status: str = "reported",
    priority: str | None = "p2",
    triage_required: bool = False,
    description: str = (
        "Secret reporter description with private phone 0909123456 and evidence details"
    ),
) -> Incident:
    inc = Incident(
        id=uuid.uuid4(),
        reporter_id=SAMPLE_REPORTER_USER_ID,
        category="water_leak",
        title="Rò nước hành lang A2",
        description=description,
        building="Tòa A",
        answers={
            "leak_amount": "large",
            "near_electricity": "no",
            "private_note": "Confidential reporter answer text",
        },
        status=status,
        priority=priority,
        department_id=department_id,
        assigned_handler_id=assigned_handler_id,
        triage_required=triage_required,
        reported_at=datetime.now(UTC),
    )
    db_session.add(inc)
    db_session.commit()
    return inc


# ===========================================================================
# 1. Fixture, Mapping & DTO Contract Verification
# ===========================================================================


def test_inbox_fixtures_and_json_contract_match():
    mappings = get_fixture_inbox_mappings()
    dtos = get_fixture_inbox_dtos()

    assert len(mappings) >= 12
    assert len(dtos) == 7

    fixture_path = REPO_ROOT / "workflows" / "events" / "inbox_mapping_fixtures.json"
    assert fixture_path.exists()
    fixture_data = json.loads(fixture_path.read_text(encoding="utf-8"))

    assert fixture_data["mappings"] == [r.model_dump(mode="json") for r in mappings]
    assert fixture_data["sample_dtos"] == [d.model_dump(mode="json") for d in dtos]

    for dto in dtos:
        serialized = json.loads(dto.model_dump_json())
        assert serialized["is_read"] is False
        assert serialized["read_at"] is None
        assert serialized["occurred_at"].endswith("Z")
        if dto.recipient_user_id == SAMPLE_REPORTER_USER_ID:
            assert serialized["deep_link"].startswith("/incidents/")
            assert "/staff/" not in serialized["deep_link"]

    for fname, expected_type in (
        ("incident_state_changed.json", EventType.INCIDENT_STATE_CHANGED),
        ("incident_commented.json", EventType.INCIDENT_COMMENTED),
        ("incident_supplemented.json", EventType.INCIDENT_SUPPLEMENTED),
    ):
        raw = json.loads((REPO_ROOT / "workflows" / "events" / fname).read_text(encoding="utf-8"))
        env = EventEnvelope.model_validate(raw)
        assert env.event_type == expected_type

    assert get_fixture_state_changed_event().event_type == EventType.INCIDENT_STATE_CHANGED
    assert get_fixture_commented_event().event_type == EventType.INCIDENT_COMMENTED
    assert get_fixture_supplemented_event().event_type == EventType.INCIDENT_SUPPLEMENTED


# ===========================================================================
# 2. Event Mapping & Recipient Resolution + Privacy Guard
# ===========================================================================


def test_event_mapping_creates_expected_recipients_and_hides_private_content(
    db_session: Session,
):
    secret_desc = "Sensitive reporter description containing evidence_photo_12345"
    inc_triage = _make_incident(
        db_session,
        department_id=DEPT_TRIAGE_ID,
        triage_required=True,
        priority=None,
        description=secret_desc,
    )
    svc = InboxService(db_session)

    # 1. incident.reported with triage_required -> reporter + triage manager
    reported_res = svc.materialize_for_incident(
        event_id=uuid.uuid4(),
        event_type=EventType.INCIDENT_REPORTED,
        incident=inc_triage,
        occurred_at=datetime.now(UTC),
    )
    db_session.commit()
    by_user = {rec.recipient_user_id: rec for rec, _ in reported_res}
    assert set(by_user) == {SAMPLE_REPORTER_USER_ID, SAMPLE_TRIAGE_MANAGER_USER_ID}
    assert by_user[SAMPLE_REPORTER_USER_ID].kind == InboxNotificationKind.INCIDENT_REPORTED.value
    assert by_user[SAMPLE_REPORTER_USER_ID].deep_link == f"/incidents/{inc_triage.id}"
    assert (
        by_user[SAMPLE_TRIAGE_MANAGER_USER_ID].kind == InboxNotificationKind.TRIAGE_REQUIRED.value
    )
    assert by_user[SAMPLE_TRIAGE_MANAGER_USER_ID].deep_link == f"/staff/incidents/{inc_triage.id}"

    for rec in by_user.values():
        assert secret_desc not in rec.title
        assert secret_desc not in rec.summary
        assert "Confidential reporter answer text" not in rec.summary
        assert "evidence" not in rec.summary.casefold()

    # 2. incident.assigned -> assigned handler
    inc_assigned = _make_incident(
        db_session,
        department_id=DEPT_FACILITIES_ID,
        assigned_handler_id=SAMPLE_HANDLER_USER_ID,
        status="assigned",
        priority="p2",
    )
    assigned_res = svc.materialize_for_incident(
        event_id=uuid.uuid4(),
        event_type=EventType.INCIDENT_ASSIGNED,
        incident=inc_assigned,
        occurred_at=datetime.now(UTC),
    )
    assert len(assigned_res) == 1
    assert assigned_res[0][0].recipient_user_id == SAMPLE_HANDLER_USER_ID
    assert assigned_res[0][0].deep_link == f"/staff/incidents/{inc_assigned.id}"

    # 3. incident.priority_changed to p1 -> electrical manager + handler
    inc_p1 = _make_incident(
        db_session,
        department_id=DEPT_ELECTRICAL_ID,
        assigned_handler_id=SAMPLE_HANDLER_USER_ID,
        status="assigned",
        priority="p1",
    )
    p1_res = svc.materialize_for_incident(
        event_id=uuid.uuid4(),
        event_type=EventType.INCIDENT_PRIORITY_CHANGED,
        incident=inc_p1,
        occurred_at=datetime.now(UTC),
    )
    assert {r.recipient_user_id for r, _ in p1_res} == {
        SAMPLE_MANAGER_USER_ID,
        SAMPLE_HANDLER_USER_ID,
    }
    assert all(r.kind == InboxNotificationKind.P1_ALERT.value for r, _ in p1_res)

    # 4. sla.escalated -> manager + handler
    sla_res = svc.materialize_for_incident(
        event_id=uuid.uuid4(),
        event_type=EventType.SLA_ESCALATED,
        incident=inc_p1,
        occurred_at=datetime.now(UTC),
    )
    assert {r.recipient_user_id for r, _ in sla_res} == {
        SAMPLE_MANAGER_USER_ID,
        SAMPLE_HANDLER_USER_ID,
    }
    assert all(r.kind == InboxNotificationKind.SLA_ESCALATED.value for r, _ in sla_res)

    # 5. incident.commented internal -> NEVER reporter
    internal_comment_res = svc.materialize_for_incident(
        event_id=uuid.uuid4(),
        event_type=EventType.INCIDENT_COMMENTED,
        incident=inc_p1,
        occurred_at=datetime.now(UTC),
        metadata={"visibility": "internal", "author_role": "handler"},
    )
    assert SAMPLE_REPORTER_USER_ID not in {r.recipient_user_id for r, _ in internal_comment_res}
    assert {r.recipient_user_id for r, _ in internal_comment_res} == {
        SAMPLE_MANAGER_USER_ID,
        SAMPLE_HANDLER_USER_ID,
    }


def test_inbox_safety_guard_blocks_evidence_internal_notes_secrets_and_staff_links():
    inc_id = uuid.uuid4()
    for bad in (
        "Attached private_evidence file at /private_evidence/abc.png",
        "Download attachment_id=123 via download?token=xyz",
        "Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig",
        "[internal] suspicious student report",
        "N8N_ENCRYPTION_KEY=supersecret",
    ):
        with pytest.raises(InboxSecurityError):
            validate_inbox_safety(
                kind=InboxNotificationKind.PUBLIC_STATE_UPDATED,
                recipient_role="reporter",
                title="[CIM] Update",
                summary=bad,
                deep_link=f"/incidents/{inc_id}",
            )

    with pytest.raises(InboxSecurityError, match="staff portal link"):
        validate_inbox_safety(
            kind=InboxNotificationKind.INCIDENT_REPORTED,
            recipient_role="reporter",
            title="[CIM] Update",
            summary="Safe text",
            deep_link=f"/staff/incidents/{inc_id}",
        )

    with pytest.raises(InboxSecurityError, match="Invalid inbox deep_link"):
        validate_inbox_safety(
            kind=InboxNotificationKind.INCIDENT_ASSIGNED,
            recipient_role="handler",
            title="[CIM] Update",
            summary="Safe text",
            deep_link="https://evil.invalid/phish",
        )

    with pytest.raises(InboxSecurityError, match="private incident text"):
        build_inbox_notification_payload(
            event_id=uuid.uuid4(),
            event_type=EventType.INCIDENT_REPORTED,
            kind=InboxNotificationKind.INCIDENT_REPORTED,
            incident_id=inc_id,
            recipient_user_id=SAMPLE_REPORTER_USER_ID,
            recipient_role="reporter",
            occurred_at=datetime.now(UTC),
            category="water_leak",
            private_snippets=["Báo cáo danh mục Rò rỉ nước"],
        )


def test_inactive_user_does_not_receive_inbox_items(db_session: Session):
    handler = db_session.get(User, SAMPLE_HANDLER_USER_ID)
    assert handler is not None
    handler.is_active = False
    db_session.commit()

    inc = _make_incident(
        db_session,
        department_id=DEPT_FACILITIES_ID,
        assigned_handler_id=SAMPLE_HANDLER_USER_ID,
        status="assigned",
    )
    res = InboxService(db_session).materialize_for_incident(
        event_id=uuid.uuid4(),
        event_type=EventType.INCIDENT_ASSIGNED,
        incident=inc,
        occurred_at=datetime.now(UTC),
    )
    assert res == []


# ===========================================================================
# 3. User Scoping, Cross-User Blocking & Auth Separation
# ===========================================================================


def test_inbox_strictly_scoped_and_blocks_cross_user_access(
    client: TestClient,
    db_session: Session,
):
    inc = _make_incident(
        db_session,
        department_id=DEPT_ELECTRICAL_ID,
        assigned_handler_id=SAMPLE_HANDLER_USER_ID,
        status="assigned",
        priority="p1",
    )
    svc = InboxService(db_session)
    svc.materialize_for_incident(
        event_id=uuid.uuid4(),
        event_type=EventType.INCIDENT_REPORTED,
        incident=inc,
        occurred_at=datetime.now(UTC),
    )
    manager_items = svc.materialize_for_incident(
        event_id=uuid.uuid4(),
        event_type=EventType.SLA_ESCALATED,
        incident=inc,
        occurred_at=datetime.now(UTC),
    )
    db_session.commit()

    reporter_headers = _issue_user_headers(db_session, SAMPLE_REPORTER_USER_ID)
    handler_headers = _issue_user_headers(db_session, SAMPLE_HANDLER_USER_ID)
    manager_headers = _issue_user_headers(db_session, SAMPLE_MANAGER_USER_ID)
    admin_headers = _issue_user_headers(db_session, SAMPLE_ADMIN_USER_ID)

    # Unauthenticated and service bearer tokens are rejected on /api/v1/inbox
    assert client.get("/api/v1/inbox").status_code == 401
    assert client.get("/api/v1/inbox", headers=SERVICE_HEADERS).status_code == 401
    # User session token is rejected on /internal/inbox/dispatch
    assert (
        client.post(
            "/internal/inbox/dispatch",
            json={
                "event_id": str(uuid.uuid4()),
                "event_type": "incident.reported",
                "incident_id": str(inc.id),
            },
            headers=reporter_headers,
        ).status_code
        == 403
    )

    # Each user sees ONLY their own notifications (even admin sees 0 here)
    rep_list = client.get("/api/v1/inbox", headers=reporter_headers)
    assert rep_list.status_code == 200
    assert len(rep_list.json()["items"]) == 1
    assert rep_list.json()["items"][0]["recipient_user_id"] == str(SAMPLE_REPORTER_USER_ID)

    mgr_list = client.get("/api/v1/inbox", headers=manager_headers)
    assert mgr_list.status_code == 200
    assert len(mgr_list.json()["items"]) == 2  # p1_alert + sla_escalated
    assert all(
        item["recipient_user_id"] == str(SAMPLE_MANAGER_USER_ID)
        for item in mgr_list.json()["items"]
    )

    han_list = client.get("/api/v1/inbox", headers=handler_headers)
    assert han_list.status_code == 200
    assert len(han_list.json()["items"]) == 1  # sla_escalated

    adm_list = client.get("/api/v1/inbox", headers=admin_headers)
    assert adm_list.status_code == 200
    assert adm_list.json()["items"] == []
    assert adm_list.json()["unread_count"] == 0

    # Cross-user access (reporter or admin trying to read/mark-read/open manager's item) -> 404
    mgr_notif_id = next(
        r.id for r, _ in manager_items if r.recipient_user_id == SAMPLE_MANAGER_USER_ID
    )
    for hdrs in (reporter_headers, admin_headers):
        assert client.get(f"/api/v1/inbox/{mgr_notif_id}", headers=hdrs).status_code == 404
        assert client.post(f"/api/v1/inbox/{mgr_notif_id}/read", headers=hdrs).status_code == 404
        assert client.get(f"/api/v1/inbox/{mgr_notif_id}/open", headers=hdrs).status_code == 404

    # Manager's notification remains unread
    assert client.get("/api/v1/inbox/unread-count", headers=manager_headers).json() == {
        "unread_count": 2
    }


# ===========================================================================
# 4. Cursor Pagination, Unread Count & Mark Read
# ===========================================================================


def test_inbox_pagination_unread_count_and_mark_read(
    client: TestClient,
    db_session: Session,
):
    repo = InboxRepository(db_session)
    inc = _make_incident(db_session)
    base_time = datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC)

    # Create 5 items for reporter: two share exact timestamp to verify deterministic id tie-breaker
    timestamps = [
        base_time,
        base_time + timedelta(seconds=10),
        base_time + timedelta(seconds=20),
        base_time + timedelta(seconds=20),
        base_time + timedelta(seconds=30),
    ]
    created_ids: list[uuid.UUID] = []
    for _idx, ts in enumerate(timestamps):
        prepared = build_inbox_notification_payload(
            event_id=uuid.uuid4(),
            event_type=EventType.INCIDENT_STATE_CHANGED,
            kind=InboxNotificationKind.PUBLIC_STATE_UPDATED,
            incident_id=inc.id,
            recipient_user_id=SAMPLE_REPORTER_USER_ID,
            recipient_role="reporter",
            occurred_at=ts,
            public_state="in_progress",
        )
        rec, created = repo.create_if_absent(prepared, now=ts)
        assert created is True
        created_ids.append(rec.id)
    db_session.commit()

    headers = _issue_user_headers(db_session, SAMPLE_REPORTER_USER_ID)

    # Page 1 (limit=2)
    p1 = client.get("/api/v1/inbox?limit=2", headers=headers)
    assert p1.status_code == 200
    d1 = p1.json()
    assert d1["unread_count"] == 5
    assert len(d1["items"]) == 2
    assert d1["next_cursor"] is not None

    # Insert a brand-new item BETWEEN page 1 and page 2 to verify cursor stability
    newest_ts = base_time + timedelta(seconds=60)
    newest_prepared = build_inbox_notification_payload(
        event_id=uuid.uuid4(),
        event_type=EventType.INCIDENT_REPORTED,
        kind=InboxNotificationKind.INCIDENT_REPORTED,
        incident_id=inc.id,
        recipient_user_id=SAMPLE_REPORTER_USER_ID,
        recipient_role="reporter",
        occurred_at=newest_ts,
        category="water_leak",
    )
    newest_rec, _ = repo.create_if_absent(newest_prepared, now=newest_ts)
    db_session.commit()

    # Page 2 & Page 3 using cursor must not duplicate or skip items from original snapshot
    p2 = client.get(f"/api/v1/inbox?limit=2&cursor={d1['next_cursor']}", headers=headers)
    assert p2.status_code == 200
    d2 = p2.json()
    assert len(d2["items"]) == 2
    assert d2["unread_count"] == 6
    assert d2["next_cursor"] is not None

    p3 = client.get(f"/api/v1/inbox?limit=2&cursor={d2['next_cursor']}", headers=headers)
    assert p3.status_code == 200
    d3 = p3.json()
    assert len(d3["items"]) == 1
    assert d3["next_cursor"] is None

    collected_ids = [item["id"] for page in (d1, d2, d3) for item in page["items"]]
    assert len(collected_ids) == 5
    assert set(collected_ids) == {str(cid) for cid in created_ids}
    assert str(newest_rec.id) not in collected_ids

    # Verify deterministic (created_at DESC, id DESC) ordering for identical-timestamp items
    tied_ids = sorted([str(created_ids[2]), str(created_ids[3])], reverse=True)
    assert collected_ids[1:3] == tied_ids

    # Invalid cursor returns 422 validation_error
    bad_cursor = client.get("/api/v1/inbox?cursor=not-valid-base64", headers=headers)
    assert bad_cursor.status_code == 422
    assert bad_cursor.json()["error"]["code"] == "validation_error"

    # Mark one item read (idempotently preserves read_at)
    target_id = d1["items"][0]["id"]
    m1 = client.post(f"/api/v1/inbox/{target_id}/read", headers=headers)
    assert m1.status_code == 200
    assert m1.json()["is_read"] is True
    first_read_at = m1.json()["read_at"]

    m2 = client.post(f"/api/v1/inbox/{target_id}/read", headers=headers)
    assert m2.status_code == 200
    assert m2.json()["read_at"] == first_read_at

    assert client.get("/api/v1/inbox/unread-count", headers=headers).json() == {"unread_count": 5}

    # Filter unread_only vs is_read=true
    unread_res = client.get("/api/v1/inbox?unread_only=true", headers=headers)
    assert len(unread_res.json()["items"]) == 5
    read_res = client.get("/api/v1/inbox?is_read=true", headers=headers)
    assert [i["id"] for i in read_res.json()["items"]] == [target_id]

    # Conflicting filters -> 422
    conflict = client.get("/api/v1/inbox?unread_only=true&is_read=true", headers=headers)
    assert conflict.status_code == 422

    # Mark all read
    all_read = client.post("/api/v1/inbox/read-all", headers=headers)
    assert all_read.status_code == 200
    assert all_read.json() == {"updated_count": 5, "unread_count": 0}
    assert client.get("/api/v1/inbox/unread-count", headers=headers).json() == {"unread_count": 0}


# ===========================================================================
# 5. Retry Dedupe & Separation of Inbox Read State from Email Sending
# ===========================================================================


def test_retry_dedupes_by_event_recipient_and_decouples_from_email_sending(
    client: TestClient,
    db_session: Session,
):
    inc = _make_incident(db_session, status="resolved", priority="p2")
    now = datetime.now(UTC)
    publish_public_state(db_session, inc, SAMPLE_REQUEST_ID, now)
    db_session.commit()

    outbox_ev = db_session.query(OutboxEvent).filter_by(incident_id=inc.id).one()

    # 1. Evaluate twice (simulating n8n retry/replay)
    r1 = client.post(
        f"/internal/events/{outbox_ev.id}/evaluate",
        json={"run_id": "nc9-run-1"},
        headers=SERVICE_HEADERS,
    )
    r2 = client.post(
        f"/internal/events/{outbox_ev.id}/evaluate",
        json={"run_id": "nc9-run-2"},
        headers=SERVICE_HEADERS,
    )
    assert r1.status_code == 200 and r2.status_code == 200

    # Also call explicit /internal/inbox/dispatch twice for the same event_id
    d1 = client.post(
        "/internal/inbox/dispatch",
        json={
            "event_id": str(outbox_ev.id),
            "event_type": "incident.state_changed",
            "incident_id": str(inc.id),
            "public_state": "resolved",
        },
        headers=SERVICE_HEADERS,
    )
    assert d1.status_code == 200
    assert d1.json()["created_count"] == 0
    assert d1.json()["deduped_count"] == 1

    # Exactly 1 inbox item exists for (outbox_ev.id, reporter)
    inbox_rows = db_session.query(InboxNotification).filter_by(event_id=outbox_ev.id).all()
    assert len(inbox_rows) == 1
    inbox_item = inbox_rows[0]
    assert inbox_item.is_read is False

    # Mark inbox read -> email notification table must remain untouched
    email_row = db_session.query(Notification).filter_by(event_id=outbox_ev.id).one()
    initial_email_status = email_row.status

    reporter_headers = _issue_user_headers(db_session, SAMPLE_REPORTER_USER_ID)
    mark_resp = client.post(f"/api/v1/inbox/{inbox_item.id}/read", headers=reporter_headers)
    assert mark_resp.status_code == 200
    assert mark_resp.json()["is_read"] is True

    db_session.expire_all()
    email_after = db_session.query(Notification).filter_by(id=email_row.id).one()
    assert email_after.status == initial_email_status

    # Replay /internal/events/{id}/evaluate AFTER user marked inbox read ->
    # must NOT reset is_read to False and must NOT duplicate
    r3 = client.post(
        f"/internal/events/{outbox_ev.id}/evaluate",
        json={"run_id": "nc9-run-3"},
        headers=SERVICE_HEADERS,
    )
    assert r3.status_code == 200
    db_session.expire_all()
    inbox_after = db_session.query(InboxNotification).filter_by(event_id=outbox_ev.id).all()
    assert len(inbox_after) == 1
    assert inbox_after[0].is_read is True
    assert inbox_after[0].read_at is not None


def test_email_failure_or_uncertain_never_blocks_inbox_and_inbox_read_never_blocks_email(
    client: TestClient,
    db_session: Session,
):
    inc = _make_incident(db_session, status="reported", priority="p2")
    event_id = uuid.uuid4()
    OutboxEventPublisher(db_session).create_and_publish(
        EventType.INCIDENT_REPORTED,
        inc.id,
        SAMPLE_REQUEST_ID,
    )
    db_session.commit()

    # Step A: Dispatch inbox FIRST via /internal/inbox/dispatch
    disp = client.post(
        "/internal/inbox/dispatch",
        json={
            "event_id": str(event_id),
            "event_type": "incident.reported",
            "incident_id": str(inc.id),
        },
        headers=SERVICE_HEADERS,
    )
    assert disp.status_code == 200
    assert disp.json()["created_count"] == 1
    inbox_id = disp.json()["items"][0]["id"]

    # Step B: Reporter reads the inbox notification BEFORE any email is sent
    reporter_headers = _issue_user_headers(db_session, SAMPLE_REPORTER_USER_ID)
    assert (
        client.post(f"/api/v1/inbox/{inbox_id}/read", headers=reporter_headers).status_code == 200
    )

    # Step C: Email dispatch runs independently; failed/uncertain email keeps inbox intact
    sender = DemoEmailSender()
    sender.set_next_outcome("uncertain")
    from app.automation.notifications import build_reported_notification

    email = build_reported_notification(inc.id, SAMPLE_REPORTER_USER_ID, "reporter@demo.invalid")
    notif, res, was_sent = dispatch_notification_task(db_session, event_id, email, sender=sender)
    db_session.commit()
    assert was_sent is True
    assert res.status == "uncertain"
    assert notif.status == "uncertain"

    # Conversely, when email fails completely, inbox item is still created and unread
    fail_event_id = uuid.uuid4()
    sender.set_next_outcome("failed")
    notif_fail, fail_res, _ = dispatch_notification_task(
        db_session, fail_event_id, email, sender=sender
    )
    db_session.commit()
    assert fail_res.status == "failed"
    assert notif_fail.status == "failed"

    disp2 = client.post(
        "/internal/inbox/dispatch",
        json={
            "event_id": str(fail_event_id),
            "event_type": "incident.reported",
            "incident_id": str(inc.id),
        },
        headers=SERVICE_HEADERS,
    )
    assert disp2.status_code == 200
    assert disp2.json()["created_count"] == 1
    assert disp2.json()["items"][0]["is_read"] is False


# ===========================================================================
# 6. Deep Link Still Checks Live Incident Permissions
# ===========================================================================


def test_deep_link_enforces_live_incident_permissions(
    client: TestClient,
    db_session: Session,
):
    inc = _make_incident(
        db_session,
        department_id=DEPT_FACILITIES_ID,
        assigned_handler_id=SAMPLE_HANDLER_USER_ID,
        status="assigned",
        priority="p2",
    )
    event_id = uuid.uuid4()
    items = InboxService(db_session).materialize_for_incident(
        event_id=event_id,
        event_type=EventType.INCIDENT_ASSIGNED,
        incident=inc,
        occurred_at=datetime.now(UTC),
    )
    db_session.commit()
    handler_inbox_id = items[0][0].id

    handler_headers = _issue_user_headers(db_session, SAMPLE_HANDLER_USER_ID)
    other_handler_headers = _issue_user_headers(db_session, OTHER_HANDLER_ID)
    reporter_headers = _issue_user_headers(db_session, SAMPLE_REPORTER_USER_ID)

    # 1. Assigned handler can open deep link and view incident
    open_ok = client.get(f"/api/v1/inbox/{handler_inbox_id}/open", headers=handler_headers)
    assert open_ok.status_code == 200
    assert open_ok.json() == {
        "notification_id": str(handler_inbox_id),
        "incident_id": str(inc.id),
        "deep_link": f"/staff/incidents/{inc.id}",
        "can_access": True,
    }
    assert client.get(f"/api/v1/incidents/{inc.id}", headers=handler_headers).status_code == 200

    # 2. Other handler cannot open this inbox item
    assert (
        client.get(
            f"/api/v1/inbox/{handler_inbox_id}/open", headers=other_handler_headers
        ).status_code
        == 404
    )

    # 3. Handler is reassigned away -> loses access so deep link /open blocks with 404
    inc.assigned_handler_id = OTHER_HANDLER_ID
    db_session.commit()

    open_revoked = client.get(f"/api/v1/inbox/{handler_inbox_id}/open", headers=handler_headers)
    assert open_revoked.status_code == 404
    assert client.get(f"/api/v1/incidents/{inc.id}", headers=handler_headers).status_code == 404

    # 4. Reporter's own inbox deep link resolves to /incidents/{id}, never /staff/
    rep_items = InboxService(db_session).materialize_for_incident(
        event_id=uuid.uuid4(),
        event_type=EventType.INCIDENT_REPORTED,
        incident=inc,
        occurred_at=datetime.now(UTC),
    )
    db_session.commit()
    rep_inbox_id = rep_items[0][0].id
    rep_open = client.get(f"/api/v1/inbox/{rep_inbox_id}/open", headers=reporter_headers)
    assert rep_open.status_code == 200
    assert rep_open.json()["deep_link"] == f"/incidents/{inc.id}"
    assert client.get(f"/api/v1/incidents/{inc.id}", headers=reporter_headers).status_code == 200


def test_comment_supplement_events_locked_user_and_downgraded_portal_link(
    client: TestClient,
    db_session: Session,
):
    # Manager reported an incident in their own department (Electrical)
    inc = Incident(
        id=uuid.uuid4(),
        reporter_id=SAMPLE_MANAGER_USER_ID,
        category="electrical_hazard",
        title="Sự cố ổ cắm phòng lab",
        description="Private description that must never leak to inbox summary",
        building="Tòa B",
        answers={"exposed_wire": "yes", "smoke_or_sparks": "no"},
        status="assigned",
        priority="p1",
        department_id=DEPT_ELECTRICAL_ID,
        assigned_handler_id=SAMPLE_HANDLER_USER_ID,
        triage_required=False,
        reported_at=datetime.now(UTC),
    )
    db_session.add(inc)
    db_session.commit()

    # 1. Public comment by staff -> notifies reporter (manager); supplement -> notifies handler
    c_resp = client.post(
        "/internal/inbox/dispatch",
        json={
            "event_id": str(uuid.uuid4()),
            "event_type": "incident.commented",
            "incident_id": str(inc.id),
            "visibility": "public",
            "author_role": "handler",
        },
        headers=SERVICE_HEADERS,
    )
    assert c_resp.status_code == 200
    assert c_resp.json()["created_count"] == 1
    assert c_resp.json()["items"][0]["kind"] == "public_comment_added"
    assert c_resp.json()["items"][0]["recipient_user_id"] == str(SAMPLE_MANAGER_USER_ID)

    s_resp = client.post(
        "/internal/inbox/dispatch",
        json={
            "event_id": str(uuid.uuid4()),
            "event_type": "incident.supplemented",
            "incident_id": str(inc.id),
        },
        headers=SERVICE_HEADERS,
    )
    assert s_resp.status_code == 200
    assert s_resp.json()["created_count"] == 1
    assert s_resp.json()["items"][0]["kind"] == "incident_supplemented"
    assert s_resp.json()["items"][0]["recipient_user_id"] == str(SAMPLE_HANDLER_USER_ID)

    # 2. P1 alert was created for manager with /staff/incidents/{id}; then incident moves
    # to Facilities dept -> manager loses staff scope (can_operate=False) but keeps reporter view
    p1_items = InboxService(db_session).materialize_for_incident(
        event_id=uuid.uuid4(),
        event_type=EventType.INCIDENT_PRIORITY_CHANGED,
        incident=inc,
        occurred_at=datetime.now(UTC),
    )
    db_session.commit()
    mgr_p1_id = next(r.id for r, _ in p1_items if r.recipient_user_id == SAMPLE_MANAGER_USER_ID)
    mgr_headers = _issue_user_headers(db_session, SAMPLE_MANAGER_USER_ID)
    assert (
        client.get(f"/api/v1/inbox/{mgr_p1_id}/open", headers=mgr_headers).json()["deep_link"]
        == f"/staff/incidents/{inc.id}"
    )

    inc.department_id = DEPT_FACILITIES_ID
    db_session.commit()
    downgraded = client.get(f"/api/v1/inbox/{mgr_p1_id}/open", headers=mgr_headers)
    assert downgraded.status_code == 200
    assert downgraded.json()["deep_link"] == f"/incidents/{inc.id}"

    # 3. Locked user loses access to inbox immediately (401)
    handler = db_session.get(User, SAMPLE_HANDLER_USER_ID)
    assert handler is not None
    handler_headers = _issue_user_headers(db_session, SAMPLE_HANDLER_USER_ID)
    assert client.get("/api/v1/inbox", headers=handler_headers).status_code == 200
    handler.is_active = False
    db_session.commit()
    assert client.get("/api/v1/inbox", headers=handler_headers).status_code == 401
