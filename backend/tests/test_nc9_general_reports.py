import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.admin.models import IncidentCategory, Location
from app.automation.models import OutboxEvent
from app.automation.publisher import OutboxEventPublisher
from app.incidents.models import IdempotencyRecord, Incident
from app.models import Department
from app.rules.engine import MANUAL_QUEUE

REPORT = {
    "category_id": "lost_found",
    "title": "Lost student card",
    "description": "I lost my student card somewhere on campus.",
    "location_status": "unknown",
    "answers": {"item": "student card"},
}
PATH = "/api/v1/incidents"


@pytest.fixture(autouse=True)
def triage_department(db_session):
    if db_session.scalar(select(Department).where(Department.name == MANUAL_QUEUE)) is None:
        db_session.add(Department(name=MANUAL_QUEUE))
        db_session.flush()


def test_general_report_create_replay_and_read(client, auth_headers, db_session):
    headers = {**auth_headers, "Idempotency-Key": str(uuid4())}
    create = client.post(PATH, json=REPORT, headers=headers)
    assert create.status_code == 201, create.text
    report = create.json()
    assert report["category_id"] == "lost_found"
    assert report["triage_required"] and report["priority"] is None
    assert report["version"] == 1 and report["location_status"] == "unknown"
    assert client.post(PATH, json=REPORT, headers=headers).status_code == 200
    changed = {**REPORT, "location_status": "not_applicable"}
    assert client.post(PATH, json=changed, headers=headers).status_code == 409
    assert db_session.scalar(select(func.count()).select_from(Incident)) == 1
    event = db_session.scalar(select(OutboxEvent))
    assert event.incident_id == UUID(report["id"]) and event.status == "pending"
    detail = client.get(create.headers["Location"], headers=auth_headers)
    assert detail.json()["category_label"] == report["category_label"]
    page = client.get(PATH, params={"category_id": report["category_id"]}, headers=auth_headers)
    assert [item["id"] for item in page.json()["items"]] == [report["id"]]


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"category_id": "missing"}, "invalid_category"),
        ({"category_id": "water_leak"}, "invalid_category"),
        ({"location_status": "known", "location_id": "missing"}, "invalid_location"),
        ({"location_status": "known"}, "validation_error"),
        ({"location_id": "A3"}, "validation_error"),
        ({"building": "A3"}, "validation_error"),
        ({"answers": {"item": {"unexpected": True}}}, "validation_error"),
    ],
)
def test_invalid_general_reports_do_not_create_records(
    client, auth_headers, db_session, changes, code
):
    response = client.post(
        PATH, json={**REPORT, **changes}, headers={**auth_headers, "Idempotency-Key": str(uuid4())}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert db_session.scalar(select(func.count()).select_from(Incident)) == 0
    assert db_session.scalar(select(func.count()).select_from(OutboxEvent)) == 0


def test_catalog_changes_apply_without_rewriting_saved_reports(client, auth_headers, db_session):
    category = IncidentCategory(code="accessibility", name="Accessibility")
    location = Location(code="LIBRARY", name="Library", location_type="building")
    db_session.add_all([category, location])
    db_session.flush()
    catalog = client.get(f"{PATH}/catalog", headers=auth_headers).json()
    assert any(entry["id"] == "accessibility" for entry in catalog["categories"])
    report = {
        **REPORT,
        "category_id": category.code,
        "location_status": "known",
        "location_id": location.code,
    }
    headers = {**auth_headers, "Idempotency-Key": str(uuid4())}
    response = client.post(PATH, json=report, headers=headers)
    assert response.status_code == 201, response.text
    assert response.json()["building"] == "Library"
    location.is_active = False
    category.name = "New label"
    db_session.flush()
    denied = client.post(
        PATH, json=report, headers={**auth_headers, "Idempotency-Key": str(uuid4())}
    )
    assert denied.json()["error"]["code"] == "invalid_location"
    category.is_active = False
    db_session.flush()
    replay = client.post(PATH, json=report, headers=headers)
    assert replay.status_code == 200 and replay.json()["category_label"] == "Accessibility"
    detail = client.get(response.headers["Location"], headers=auth_headers)
    assert detail.json()["category_label"] == "Accessibility"
    denied = client.post(
        PATH, json=report, headers={**auth_headers, "Idempotency-Key": str(uuid4())}
    )
    assert denied.json()["error"]["code"] == "invalid_category"


def test_published_fixtures_work_on_postgres(client, auth_headers):
    fixture = Path(__file__).parents[2] / "docs/fixtures/n2-nc9-reports.json"
    reports = json.loads(fixture.read_text(encoding="utf-8"))
    for payload in reports["valid"]:
        headers = {**auth_headers, "Idempotency-Key": str(uuid4())}
        response = client.post(PATH, json=payload, headers=headers)
        assert response.status_code == 201, response.text
        assert response.json()["location_status"] == payload["location_status"]
    for case in reports["invalid"]:
        headers = {**auth_headers, "Idempotency-Key": str(uuid4())}
        response = client.post(PATH, json=case["payload"], headers=headers)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == case["expected_code"]


def test_general_report_rolls_back_when_outbox_cannot_be_saved(
    client, auth_headers, db_session, monkeypatch
):
    def fail_publish(*args, **kwargs):
        raise RuntimeError("outbox unavailable")

    monkeypatch.setattr(OutboxEventPublisher, "create_and_publish", fail_publish)
    with pytest.raises(RuntimeError, match="outbox unavailable"):
        client.post(PATH, json=REPORT, headers={**auth_headers, "Idempotency-Key": str(uuid4())})
    for model in (Incident, IdempotencyRecord, OutboxEvent):
        assert db_session.scalar(select(func.count()).select_from(model)) == 0
