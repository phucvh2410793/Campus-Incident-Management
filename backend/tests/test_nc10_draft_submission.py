from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import sessionmaker

from app.admin.models import IncidentCategory
from app.automation.models import OutboxEvent
from app.automation.publisher import OutboxEventPublisher
from app.incidents.experience_models import IncidentDraft
from app.incidents.models import IdempotencyRecord, Incident
from app.incidents.schemas import validate_incident_create
from app.incidents.service import create_incident
from app.models import Department, User
from app.rules.engine import MANUAL_QUEUE
from app.rules.models import RuleEvaluation

PATH = "/api/v1/incidents"
DRAFTS = f"{PATH}/drafts/current"
REPORT = {
    "category_id": "lost_found",
    "title": "Lost student card",
    "description": "I lost my student card somewhere on campus.",
    "location_status": "unknown",
}
PAYLOAD = {
    "category": "lost_found",
    "title": REPORT["title"],
    "description": REPORT["description"],
    "building": "",
    "location_detail": "",
    "observed_at": "",
    "answers": {},
}


@pytest.fixture
def triage_department(db_session):
    if db_session.scalar(select(Department).where(Department.name == MANUAL_QUEUE)) is None:
        db_session.add(Department(name=MANUAL_QUEUE))
        db_session.flush()


def save_draft(client, headers):
    response = client.put(
        DRAFTS, headers=headers, json={"expected_version": None, "payload": PAYLOAD}
    )
    assert response.status_code == 200, response.text
    return response.json()


def submission_headers(headers, draft):
    return {**headers, "Idempotency-Key": draft["id"], "Draft-Version": str(draft["version"])}


def assert_counts(db, expected):
    for model in (Incident, IdempotencyRecord, OutboxEvent):
        assert db.scalar(select(func.count()).select_from(model)) == expected


@pytest.mark.usefixtures("triage_department")
def test_draft_submission_and_retry_are_atomic(client, auth_headers, db_session):
    draft = save_draft(client, auth_headers)
    assert_counts(db_session, 0)
    headers = submission_headers(auth_headers, draft)
    response = client.post(PATH, json=REPORT, headers=headers)
    assert response.status_code == 201, response.text
    assert client.get(DRAFTS, headers=auth_headers).status_code == 404
    new = save_draft(client, auth_headers)
    replay = client.post(PATH, json=REPORT, headers=headers)
    assert replay.status_code == 200
    assert replay.json()["id"] == response.json()["id"]
    assert client.get(DRAFTS, headers=auth_headers).json()["id"] == new["id"]
    assert (
        client.post(PATH, json={**REPORT, "title": "Changed title"}, headers=headers).status_code
        == 409
    )
    assert_counts(db_session, 1)


def test_stale_draft_never_consumes_replacement(client, auth_headers, db_session):
    draft = save_draft(client, auth_headers)
    updated = client.put(
        DRAFTS,
        headers=auth_headers,
        json={"expected_id": draft["id"], "expected_version": 1, "payload": PAYLOAD},
    ).json()
    stale = client.post(PATH, json=REPORT, headers=submission_headers(auth_headers, draft))
    assert stale.status_code == 409
    assert client.get(DRAFTS, headers=auth_headers).json()["version"] == 2
    assert (
        client.delete(
            DRAFTS,
            headers=auth_headers,
            params={"expected_id": draft["id"], "expected_version": updated["version"]},
        ).status_code
        == 204
    )
    replacement = save_draft(client, auth_headers)
    assert (
        client.put(
            DRAFTS,
            headers=auth_headers,
            json={"expected_id": draft["id"], "expected_version": 1, "payload": PAYLOAD},
        ).status_code
        == 409
    )
    assert (
        client.delete(
            DRAFTS,
            headers=auth_headers,
            params={"expected_id": draft["id"], "expected_version": 1},
        ).status_code
        == 409
    )
    assert client.get(DRAFTS, headers=auth_headers).json()["id"] == replacement["id"]
    assert_counts(db_session, 0)


@pytest.mark.usefixtures("triage_department")
def test_failed_submission_keeps_draft(client, auth_headers, db_session, monkeypatch):
    draft = save_draft(client, auth_headers)
    headers = submission_headers(auth_headers, draft)
    category = db_session.scalar(
        select(IncidentCategory).where(IncidentCategory.code == "lost_found")
    )
    category.is_active = False
    db_session.commit()
    assert client.post(PATH, json=REPORT, headers=headers).status_code == 422
    assert client.get(DRAFTS, headers=auth_headers).json()["id"] == draft["id"]
    category.is_active = True
    db_session.commit()

    def fail_publish(*args, **kwargs):
        raise RuntimeError("outbox unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(OutboxEventPublisher, "create_and_publish", fail_publish)
        with pytest.raises(RuntimeError, match="outbox unavailable"):
            client.post(PATH, json=REPORT, headers=headers)
    assert client.get(DRAFTS, headers=auth_headers).json()["id"] == draft["id"]
    assert_counts(db_session, 0)
    assert client.post(PATH, json=REPORT, headers=headers).status_code == 201
    assert_counts(db_session, 1)


def test_wrong_draft_id_and_invalid_version_are_rejected(client, auth_headers, db_session):
    draft = save_draft(client, auth_headers)
    headers = submission_headers(auth_headers, draft)
    assert (
        client.post(
            PATH, json=REPORT, headers={**headers, "Idempotency-Key": str(uuid4())}
        ).status_code
        == 409
    )
    assert (
        client.post(PATH, json=REPORT, headers={**headers, "Draft-Version": "0"}).status_code == 422
    )
    assert client.get(DRAFTS, headers=auth_headers).json()["id"] == draft["id"]
    assert_counts(db_session, 0)


def test_concurrent_draft_submissions_create_one_incident(test_engine):
    factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    reporter_id, draft_id = uuid4(), uuid4()
    created_department = None
    with factory.begin() as db:
        if db.scalar(select(Department).where(Department.name == MANUAL_QUEUE)) is None:
            created_department = uuid4()
            db.add(Department(id=created_department, name=MANUAL_QUEUE))
        db.add(
            User(
                id=reporter_id,
                email=f"{reporter_id}@example.invalid",
                display_name="Draft race test",
                password_hash="test-only",
                role="reporter",
            )
        )
        db.flush()
        db.add(
            IncidentDraft(
                owner_id=reporter_id,
                id=draft_id,
                version=1,
                updated_at=datetime.now(UTC),
                payload=PAYLOAD,
            )
        )
    barrier = Barrier(2)

    def submit(_):
        with factory() as db:
            barrier.wait(timeout=10)
            incident, created = create_incident(
                db,
                reporter_id,
                draft_id,
                validate_incident_create(REPORT),
                uuid4(),
                1,
            )
            return incident.id, created

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(submit, range(2)))
        assert results[0][0] == results[1][0]
        assert sorted(created for _, created in results) == [False, True]
        with factory() as db:
            assert db.get(IncidentDraft, reporter_id) is None
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(OutboxEvent)
                    .where(OutboxEvent.incident_id == results[0][0])
                )
                == 1
            )
    finally:
        with factory.begin() as db:
            incident_ids = select(Incident.id).where(Incident.reporter_id == reporter_id)
            db.execute(delete(OutboxEvent).where(OutboxEvent.incident_id.in_(incident_ids)))
            db.execute(delete(RuleEvaluation).where(RuleEvaluation.incident_id.in_(incident_ids)))
            db.execute(delete(IdempotencyRecord).where(IdempotencyRecord.user_id == reporter_id))
            db.execute(delete(Incident).where(Incident.reporter_id == reporter_id))
            db.execute(delete(IncidentDraft).where(IncidentDraft.owner_id == reporter_id))
            db.execute(delete(User).where(User.id == reporter_id))
            if created_department is not None:
                db.execute(delete(Department).where(Department.id == created_department))
