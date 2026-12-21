from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select

from app.auth.security import hash_password
from app.incidents.models import Incident
from app.models import Department, User
from app.rules.engine import MANUAL_QUEUE

INCIDENTS = "/api/v1/incidents"
INBOX = "/api/v1/inbox"
DRAFTS = f"{INCIDENTS}/drafts/current"
PASSWORD = "Integrated-test-password!"


def login(client, db, role):
    user = User(
        email=f"{uuid4()}@example.com",
        role=role,
        display_name="Integration test",
        password_hash=hash_password(PASSWORD),
    )
    db.add(user)
    db.flush()
    response = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_current_draft_is_owner_scoped_and_versioned(client, db_session, auth_headers):
    other = login(client, db_session, "reporter")
    payload = {
        "category": "lost_found",
        "title": "Lost student card",
        "building": "",
        "description": "",
        "observed_at": "",
        "location_detail": "",
        "answers": {},
    }
    saved = client.put(
        DRAFTS,
        headers=auth_headers,
        json={"expected_version": None, "payload": payload},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 1
    assert client.get(DRAFTS, headers=other).status_code == 404
    assert client.get(DRAFTS, headers=auth_headers).json()["payload"]["title"] == payload["title"]
    assert (
        client.put(
            DRAFTS,
            headers=auth_headers,
            json={"expected_version": None, "payload": payload},
        ).status_code
        == 409
    )
    assert client.delete(f"{DRAFTS}?expected_version=2", headers=auth_headers).status_code == 409
    assert client.delete(f"{DRAFTS}?expected_version=1", headers=auth_headers).status_code == 204


def test_admin_catalog_reporter_reply_and_notifications_share_real_api(
    client,
    db_session,
    auth_headers,
):
    admin = login(client, db_session, "administrator")
    if db_session.scalar(select(Department).where(Department.name == MANUAL_QUEUE)) is None:
        db_session.add(Department(name=MANUAL_QUEUE))
        db_session.flush()
    category = client.post(
        "/api/v1/admin/categories",
        headers=admin,
        json={"code": "library_noise", "name": "Library noise"},
    )
    assert category.status_code == 201, category.text
    body = {
        "category_id": "library_noise",
        "title": "Noise near the library",
        "description": "A recurring noise was heard near the study space.",
        "location_status": "known",
        "location_id": "A3",
    }
    created = client.post(
        INCIDENTS,
        headers={**auth_headers, "Idempotency-Key": str(uuid4())},
        json=body,
    )
    assert created.status_code == 201, created.text
    incident_id = created.json()["id"]
    path = f"{INCIDENTS}/{incident_id}"
    request = client.post(
        f"{path}/info-requests",
        headers=admin,
        json={"expected_version": 1, "text": "Could you name the floor?"},
    )
    assert request.status_code == 201, request.text
    items = client.get(INBOX, headers=auth_headers).json()["items"]
    notification = next(item for item in items if item["kind"] == "information_requested")
    assert notification["incident_id"] == incident_id
    assert "Could you" not in str(notification)
    link = client.get(f"{INBOX}/{notification['id']}/open", headers=auth_headers)
    assert link.status_code == 200 and link.json()["incident_id"] == incident_id
    queue = client.get(
        INCIDENTS,
        headers=admin,
        params={"queue": "awaiting_information", "category_id": "library_noise"},
    )
    assert [item["id"] for item in queue.json()["items"]] == [incident_id]
    reply = client.post(
        f"{path}/info-requests/{request.json()['id']}/reply",
        headers=auth_headers,
        json={"expected_version": 2, "text": "The second floor."},
    )
    assert reply.status_code == 200, reply.text
    assert reply.json()["status"] == "answered"

    # Use a resolved record to exercise the reporter-only confirmation boundary.
    incident = db_session.get(Incident, UUID(incident_id))
    incident.status = "resolved"
    incident.resolved_at = datetime.now(UTC)
    db_session.commit()
    confirmed = client.post(
        f"{path}/resolution-confirmation",
        headers=auth_headers,
        json={"expected_version": 3, "decision": "confirmed"},
    )
    assert confirmed.status_code == 200, confirmed.text
    reread = client.get(f"{path}/feedback", headers=auth_headers)
    assert reread.json()["resolution_confirmation"]["status"] == "confirmed"
    history = client.get(f"{path}/history", headers=auth_headers)
    assert history.status_code == 200
    assert {
        "incident.information_requested",
        "incident.information_replied",
        "incident.resolution_confirmed",
    } <= {item["action"] for item in history.json()["items"]}
