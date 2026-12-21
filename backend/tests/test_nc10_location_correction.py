"""N4 NC10: location correction with audit and inbox event on real PostgreSQL.

The reporter who owns the incident, or staff who can operate it, may correct
building/location_detail while the incident is still open. The original
location stays in the audit log, the version increments once, and the other
side receives a location_corrected inbox notification in the same
transaction. Requires TEST_DATABASE_URL pointing at campus_incident_test
(see docs/development.md).
"""

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.auth.security import hash_password
from app.auth.seed_extension import seed_catalog
from app.automation.models import InboxNotification, OutboxEvent
from app.incidents.models import Incident
from app.models import Department, User
from app.rules.engine import MANUAL_QUEUE
from app.workflow.models import AuditLog

PASSWORD = "Nc10-location-test-123!"
INCIDENTS = "/api/v1/incidents"
INBOX = "/api/v1/inbox"

WATER_LEAK_NEAR_POWER = {
    "category": "water_leak",
    "title": "Leak near classroom 205",
    "description": "Water is dripping from the ceiling onto the hallway floor.",
    "building": "Building A",
    "location_detail": "Floor 2",
    "answers": {"leak_amount": "small", "near_electricity": "yes", "slip_risk": True},
}


@pytest.fixture
def case(client, db_session):
    """Seed departments and users; log each in through the real auth API."""
    facilities = Department(id=uuid4(), name="Cơ sở vật chất")
    electrical = Department(id=uuid4(), name="Điện và an toàn")
    db_session.add_all([facilities, electrical])
    db_session.flush()

    users = {}
    headers = {}
    for label, role, department in (
        ("reporter", "reporter", None),
        ("other_reporter", "reporter", None),
        ("handler", "handler", facilities),
        ("other_handler", "handler", electrical),
        ("admin", "administrator", None),
    ):
        user = User(
            id=uuid4(),
            email=f"nc10-{label}-{uuid4().hex}@example.com",
            display_name=label,
            password_hash=hash_password(PASSWORD),
            role=role,
            department_id=department.id if department else None,
            is_active=True,
        )
        db_session.add(user)
        db_session.flush()
        login = client.post(
            "/api/v1/auth/login",
            json={"email": user.email, "password": PASSWORD},
        )
        assert login.status_code == 200, login.text
        users[label] = user
        headers[label] = {"Authorization": f"Bearer {login.json()['access_token']}"}
    return SimpleNamespace(
        db=db_session,
        facilities=facilities,
        users=users,
        headers=headers,
    )


def create_assigned_incident(client, case):
    created = client.post(
        INCIDENTS,
        json=WATER_LEAK_NEAR_POWER,
        headers={**case.headers["reporter"], "Idempotency-Key": str(uuid4())},
    )
    assert created.status_code == 201, created.text
    incident_id = created.json()["id"]
    assigned = client.post(
        f"{INCIDENTS}/{incident_id}/assign",
        json={
            "department_id": str(case.facilities.id),
            "handler_id": str(case.users["handler"].id),
            "reason": "Assign to facilities handler",
            "expected_version": 1,
        },
        headers=case.headers["admin"],
    )
    assert assigned.status_code == 200, assigned.text
    return incident_id


def correct(client, headers, incident_id, version, **overrides):
    body = {
        "expected_version": version,
        "building": "Building B",
        "location_detail": "Floor 3",
        "reason": "Wrong building in the original report",
    }
    body.update(overrides)
    return client.post(
        f"{INCIDENTS}/{incident_id}/location-correction",
        json=body,
        headers=headers,
    )


def inbox_kinds(client, headers, incident_id):
    items = client.get(INBOX, headers=headers).json()["items"]
    return [item["kind"] for item in items if item["incident_id"] == incident_id]


def test_reporter_corrects_location_with_audit_and_inbox(client, case):
    incident_id = create_assigned_incident(client, case)

    corrected = correct(client, case.headers["reporter"], incident_id, 2)
    assert corrected.status_code == 200, corrected.text
    assert corrected.json() == {
        "incident_id": incident_id,
        "building": "Building B",
        "location_detail": "Floor 3",
        "version": 3,
        "location_id": None,
        "location_status": None,
    }

    reread = client.get(f"{INCIDENTS}/{incident_id}", headers=case.headers["reporter"])
    assert reread.json()["building"] == "Building B"
    assert reread.json()["location_detail"] == "Floor 3"
    assert reread.json()["version"] == 3

    audit = case.db.scalar(
        select(AuditLog).where(
            AuditLog.incident_id == UUID(incident_id),
            AuditLog.action == "location_corrected",
        )
    )
    assert audit is not None
    assert audit.before == {
        "version": 2,
        "building": "Building A",
        "location_detail": "Floor 2",
    }
    assert audit.after == {
        "version": 3,
        "building": "Building B",
        "location_detail": "Floor 3",
        "reason": "Wrong building in the original report",
    }

    assert "location_corrected" in inbox_kinds(client, case.headers["handler"], incident_id)
    assert "location_corrected" not in inbox_kinds(client, case.headers["reporter"], incident_id)


def test_staff_corrects_location_and_reporter_is_notified(client, case):
    incident_id = create_assigned_incident(client, case)

    corrected = correct(client, case.headers["handler"], incident_id, 2)
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["version"] == 3
    assert "location_corrected" in inbox_kinds(client, case.headers["reporter"], incident_id)
    assert "location_corrected" not in inbox_kinds(client, case.headers["handler"], incident_id)


def test_feedback_links_immediate_inbox_to_transactional_outbox(client, case):
    incident_id = create_assigned_incident(client, case)
    response = client.post(
        f"{INCIDENTS}/{incident_id}/info-requests",
        json={"expected_version": 2, "text": "Could you confirm the floor?"},
        headers=case.headers["handler"],
    )
    assert response.status_code == 201, response.text
    event = case.db.scalar(
        select(OutboxEvent).where(
            OutboxEvent.incident_id == UUID(incident_id),
            OutboxEvent.event_type == "incident.information_requested",
        )
    )
    assert event is not None and event.payload["actor_id"] == str(case.users["handler"].id)
    assert "text" not in event.payload
    notifications = case.db.scalars(
        select(InboxNotification).where(InboxNotification.event_id == event.id)
    ).all()
    assert [notice.recipient_user_id for notice in notifications] == [case.users["reporter"].id]


@pytest.mark.parametrize("original_location", ["A3", None])
def test_general_report_correction_updates_catalog_and_preserves_original_location(
    client, case, original_location
):
    seed_catalog(case.db)
    if case.db.scalar(select(Department).where(Department.name == MANUAL_QUEUE)) is None:
        case.db.add(Department(name=MANUAL_QUEUE))
    case.db.flush()
    original_status = "known" if original_location else "unknown"
    reporter_headers = case.headers["reporter"]
    created = client.post(
        INCIDENTS,
        json={
            "category_id": "lost_found",
            "title": "Lost student card",
            "description": "I left my student card in a classroom after the lecture.",
            "location_status": original_status,
            "location_id": original_location,
        },
        headers={**reporter_headers, "Idempotency-Key": str(uuid4())},
    )
    assert created.status_code == 201, created.text
    incident_id = created.json()["id"]
    bad = correct(client, reporter_headers, incident_id, 1, location_id="MISSING")
    assert bad.status_code == 422, bad.text
    corrected = correct(client, reporter_headers, incident_id, 1, location_id="A2")
    assert corrected.status_code == 200, corrected.text
    for details in (
        corrected.json(),
        client.get(f"{INCIDENTS}/{incident_id}", headers=reporter_headers).json(),
    ):
        assert details["version"] == 2
        assert details["location_id"] == "A2"
        assert details["location_status"] == "known"
        assert details["building"] == "Tòa nhà A2"
    audit = case.db.scalar(
        select(AuditLog).where(
            AuditLog.incident_id == UUID(incident_id), AuditLog.action == "location_corrected"
        )
    )
    assert audit.before["location_id"] == original_location
    assert audit.before["location_status"] == original_status
    assert audit.after["location_id"] == "A2"


def test_location_correction_negative_cases(client, case):
    incident_id = create_assigned_incident(client, case)

    stale = correct(client, case.headers["reporter"], incident_id, 1)
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "version_conflict"

    other_reporter = correct(client, case.headers["other_reporter"], incident_id, 2)
    assert other_reporter.status_code == 404, other_reporter.text

    other_handler = correct(client, case.headers["other_handler"], incident_id, 2)
    assert other_handler.status_code == 404, other_handler.text

    empty_building = correct(client, case.headers["reporter"], incident_id, 2, building="  ")
    assert empty_building.status_code == 422, empty_building.text

    short_reason = correct(client, case.headers["reporter"], incident_id, 2, reason="no")
    assert short_reason.status_code == 422, short_reason.text

    incident = case.db.get(Incident, UUID(incident_id))
    assert incident.version == 2
    assert incident.building == "Building A"
    assert incident.location_detail == "Floor 2"

    incident.status = "resolved"
    case.db.commit()
    resolved = correct(client, case.headers["reporter"], incident_id, 2)
    assert resolved.status_code == 409, resolved.text
    assert resolved.json()["error"]["code"] == "invalid_transition"
