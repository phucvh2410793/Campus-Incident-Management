"""Final N3 acceptance against PostgreSQL and the real API boundary."""

import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_incident_create_api import WATER_LEAK
from test_n3_w8_w9_api import admin_headers

from app.automation.models import OutboxEvent
from app.automation.service_auth import (
    DEFAULT_DEMO_SERVICE_TOKEN,
    get_optional_db,
    token_manager,
)
from app.main import app
from app.models import Department
from app.rules.models import RuleEvaluation
from app.sla.policy import calculate_deadline

CASES = json.loads(
    (Path(__file__).parents[2] / "docs/fixtures/n3_cases.json").read_text(encoding="utf-8")
)["classification_cases"]
SERVICE_HEADERS = {"Authorization": f"Bearer {DEFAULT_DEMO_SERVICE_TOKEN}"}


@pytest.fixture
def departments(db_session):
    result = {}
    for name in ("Cơ sở vật chất", "Điện và an toàn", "IT/Security", "Hàng đợi phân loại thủ công"):
        department = db_session.scalar(sa.select(Department).where(Department.name == name))
        if department is None:
            department = Department(name=name)
            db_session.add(department)
        db_session.flush()
        result[name] = department
    return result


@pytest.fixture
def service_db(client, db_session, monkeypatch):
    monkeypatch.delenv("CIM_INTERNAL_SERVICE_BEARER_TOKENS", raising=False)
    monkeypatch.delenv("INTERNAL_SERVICE_BEARER_TOKENS", raising=False)
    monkeypatch.delenv("CIM_INTERNAL_SERVICE_TOKEN_HASHES", raising=False)
    token_manager.reset()
    app.dependency_overrides[get_optional_db] = lambda: db_session
    yield
    app.dependency_overrides.pop(get_optional_db, None)
    token_manager.reset()


def create(client, auth_headers, case):
    response = client.post(
        "/api/v1/incidents",
        json={**WATER_LEAK, **case["request"]},
        headers={**auth_headers, "Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 201, response.text
    return response.json()


def event_for(db, incident_id):
    return db.scalar(
        sa.select(OutboxEvent).where(
            OutboxEvent.incident_id == UUID(incident_id),
            OutboxEvent.event_type == "incident.reported",
        )
    )


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["test_id"])
def test_fixture_matches_create_and_event_replay(
    client, db_session, auth_headers, departments, service_db, case, monkeypatch
):
    incident = create(client, auth_headers, case)
    expected = case["expected"]
    for field in ("severity", "priority", "triage_required"):
        assert incident[field] == expected[field]
    assert incident["department_id"] == str(departments[expected["department"]].id)
    assert incident["rule_evaluation"] == expected
    if expected["priority"] is None:
        assert incident["acknowledgment_deadline_at"] is None
    else:
        from datetime import datetime

        assert datetime.fromisoformat(incident["acknowledgment_deadline_at"]) == calculate_deadline(
            datetime.fromisoformat(incident["reported_at"]), expected["priority"]
        )
    event = event_for(db_session, incident["id"])

    def unexpected_evaluation(*_args):
        raise AssertionError("Webhook must not reclassify a record already classified at create")

    monkeypatch.setattr("app.rules.engine.evaluate_incident", unexpected_evaluation)
    first = client.post(
        f"/internal/events/{event.id}/evaluate",
        headers=SERVICE_HEADERS,
        json={"run_id": "w12-first"},
    )
    replay = client.post(
        f"/internal/events/{event.id}/evaluate",
        headers=SERVICE_HEADERS,
        json={"run_id": "w12-replay"},
    )
    assert first.status_code == replay.status_code == 200, first.text
    assert first.json() == replay.json()
    assert first.json()["priority"] == (
        expected["priority"].upper() if expected["priority"] else None
    )
    assert (
        client.get(f"/api/v1/incidents/{incident['id']}", headers=auth_headers).json() == incident
    )
    assert (
        db_session.scalar(
            sa.select(sa.func.count())
            .select_from(RuleEvaluation)
            .where(RuleEvaluation.incident_id == UUID(incident["id"]))
        )
        == 1
    )


@pytest.mark.parametrize("evaluate_before_triage", [False, True])
def test_delayed_or_replayed_event_preserves_manual_decision(
    client, db_session, auth_headers, departments, service_db, evaluate_before_triage
):
    incident = create(client, auth_headers, CASES[-1])
    event = event_for(db_session, incident["id"])
    path = f"/internal/events/{event.id}/evaluate"
    before = None
    if evaluate_before_triage:
        before = client.post(path, headers=SERVICE_HEADERS, json={"run_id": "before-triage"})
        assert before.status_code == 200
    admin = admin_headers(client, db_session)
    triage = client.post(
        f"/api/v1/incidents/{incident['id']}/triage",
        headers=admin,
        json={
            "expected_version": 1,
            "department_id": str(departments["Điện và an toàn"].id),
            "severity": "high",
            "priority": "p1",
            "reason": "Human inspection confirmed risk",
        },
    )
    assert triage.status_code == 200, triage.text
    result = client.post(path, headers=SERVICE_HEADERS, json={"run_id": "late-event"})
    assert result.status_code == 200, result.text
    if before is not None:
        assert result.json() == before.json()
    else:
        assert result.json()["priority"] == "P1"
    current = client.get(f"/api/v1/incidents/{incident['id']}", headers=auth_headers).json()
    assert current == triage.json()
    assert current["version"] == 2
    assert current["priority"] == "p1"
    assert current["department_id"] == str(departments["Điện và an toàn"].id)
    assert (
        event.payload.get("evaluation_result") is None
    )  # Snapshot is never forwarded in webhook data.
