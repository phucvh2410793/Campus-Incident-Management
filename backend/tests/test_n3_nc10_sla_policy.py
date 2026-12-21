"""N3-NC10 tests: review SLA by category, UTC, dedup, and non-paused deadlines."""

from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest
import sqlalchemy as sa
from test_n3_w8_w9_api import admin_headers

from app.auth.seed_extension import seed_catalog
from app.incidents.experience_models import InformationRequest
from app.incidents.models import Incident
from app.models import Department
from app.rules.engine import MANUAL_QUEUE
from app.sla.models import Escalation
from app.sla.policy import calculate_review_deadline, should_alert_for_review
from app.sla.service import SlaEscalationService

REPORTED_AT = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("category", "expected"),
    [
        ("facility_damage", timedelta(minutes=30)),
        ("sanitation", timedelta(minutes=30)),
        ("student_service", timedelta(hours=1)),
        ("lost_found", timedelta(hours=2)),
        ("other_unknown", timedelta(minutes=15)),
        ("water_leak", timedelta(minutes=15)),
    ],
)
def test_category_review_sla_utc(category, expected):
    local_time = REPORTED_AT.astimezone(timezone(timedelta(hours=7)))
    deadline = calculate_review_deadline(local_time, category)
    assert deadline == REPORTED_AT + expected
    assert not should_alert_for_review(local_time, deadline - timedelta(seconds=1), True, category)
    assert should_alert_for_review(local_time, deadline, True, category)


def test_review_sla_job_dedup_and_not_paused_by_info_request(db_session, test_user):
    incident = Incident(
        id=uuid4(),
        reporter_id=test_user.id,
        category="facility_damage",
        title="Broken door handle",
        description="Door handle is broken in room A2-101.",
        building="Building A2",
        answers={},
        status="assigned",
        triage_required=True,
        priority=None,
        reported_at=REPORTED_AT,
    )
    db_session.add(incident)
    db_session.flush()
    db_session.add(
        InformationRequest(
            id=uuid4(),
            incident_id=incident.id,
            prompt="Send photo",
            requested_by=test_user.id,
            requested_at=REPORTED_AT + timedelta(minutes=5),
        )
    )
    db_session.flush()

    assert SlaEscalationService(db_session).check(REPORTED_AT + timedelta(minutes=29)) == (1, 0)
    assert SlaEscalationService(db_session).check(REPORTED_AT + timedelta(minutes=30)) == (1, 1)
    assert SlaEscalationService(db_session).check(REPORTED_AT + timedelta(minutes=45)) == (1, 0)
    row = db_session.scalar(sa.select(Escalation).where(Escalation.incident_id == incident.id))
    assert row is not None and row.priority == "review"


@pytest.mark.parametrize(
    "category", ["facility_damage", "sanitation", "student_service", "lost_found", "other_unknown"]
)
def test_general_report_routes_to_review_then_manual_department(
    client, db_session, auth_headers, category
):
    seed_catalog(db_session)
    manual_queue = db_session.scalar(sa.select(Department).where(Department.name == MANUAL_QUEUE))
    if manual_queue is None:
        manual_queue = Department(name=MANUAL_QUEUE)
        db_session.add(manual_queue)
    destination = Department(name=f"NC10 processing {uuid4()}")
    db_session.add(destination)
    db_session.flush()
    data = {
        "category_id": category,
        "title": "Campus issue for manual review",
        "description": "Details require a manual review before department assignment.",
        "location_status": "unknown",
    }
    headers = {**auth_headers, "Idempotency-Key": str(uuid4())}
    created = client.post("/api/v1/incidents", json=data, headers=headers)
    assert created.status_code == 201, created.text
    incident = created.json()
    assert incident["triage_required"] is True
    assert incident["department_id"] == str(manual_queue.id)
    assert incident["priority"] is None and incident["acknowledgment_deadline_at"] is None
    replay = client.post("/api/v1/incidents", json=data, headers=headers)
    assert replay.status_code == 200 and replay.json()["id"] == incident["id"]

    triaged = client.post(
        f"/api/v1/incidents/{incident['id']}/triage",
        json={
            "expected_version": incident["version"],
            "department_id": str(destination.id),
            "severity": "medium",
            "priority": "p2",
            "reason": "Manual routing confirmed for the report",
        },
        headers=admin_headers(client, db_session),
    )
    assert triaged.status_code == 200, triaged.text
    updated = triaged.json()
    assert updated["department_id"] == str(destination.id) and updated["priority"] == "p2"
    assert updated["triage_required"] is False
    assert datetime.fromisoformat(updated["acknowledgment_deadline_at"]) == (
        datetime.fromisoformat(incident["reported_at"]) + timedelta(hours=2)
    )
