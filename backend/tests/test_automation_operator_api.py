from uuid import uuid4

import sqlalchemy as sa
from test_incident_read_api import make_incident, make_user

from app.admin.models import AdminAuditLog
from app.automation.models import OutboxEvent
from app.automation.publisher import OutboxEventPublisher
from app.automation.schemas import EventType
from app.models import Department


def test_browser_automation_scope_retry_and_audit(client, db_session):
    department = Department(id=uuid4(), name=f"Operator {uuid4()}")
    db_session.add(department)
    db_session.flush()
    reporter, reporter_headers = make_user(client, db_session, "reporter")
    _, admin_headers = make_user(client, db_session, "administrator")
    _, manager_headers = make_user(client, db_session, "department_manager", department.id)
    incident = make_incident(db_session, reporter.id, 920001, department_id=department.id)
    other = make_incident(db_session, reporter.id, 920002)
    publisher = OutboxEventPublisher(db_session)
    for item in (incident, other):
        envelope = publisher.create_and_publish(EventType.INCIDENT_REPORTED, item.id, uuid4())
        event = db_session.get(OutboxEvent, envelope.event_id)
        event.status = "failed"
        event.error_message = "Authorization: Bearer confidential-test-token"
    db_session.flush()
    assert client.get("/api/v1/automation/outbox").status_code == 401
    assert client.get("/api/v1/automation/outbox", headers=reporter_headers).status_code == 403
    rows = client.get("/api/v1/automation/outbox", headers=manager_headers).json()["items"]
    assert len(rows) == 1 and rows[0]["incident_id"] == str(incident.id)
    assert "confidential-test-token" not in str(rows)
    assert "payload" not in rows[0] and "lease_token" not in rows[0]
    assert len(client.get("/api/v1/automation/outbox", headers=admin_headers).json()["items"]) == 2
    path = f"/api/v1/automation/outbox/{rows[0]['id']}/retry"
    assert (
        client.post(path, json={"reason": "Checking delivery"}, headers=manager_headers).status_code
        == 403
    )
    assert client.post(path, json={"reason": "     "}, headers=admin_headers).status_code == 422
    response = client.post(path, json={"reason": "Checked test receiver"}, headers=admin_headers)
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "pending"
    assert (
        client.post(path, json={"reason": "Already retried"}, headers=admin_headers).status_code
        == 409
    )
    audit = db_session.scalar(
        sa.select(AdminAuditLog).where(AdminAuditLog.action == "automation.event_retry")
    )
    assert audit is not None and audit.after["reason"] == "Checked test receiver"
    assert client.get("/api/v1/automation/notifications", headers=manager_headers).json() == {
        "items": []
    }


def test_assignment_directory_uses_live_users_and_department_scope(client, db_session):
    department = Department(id=uuid4(), name=f"Directory {uuid4()}")
    other = Department(id=uuid4(), name=f"Other {uuid4()}")
    db_session.add_all([department, other])
    db_session.flush()
    handler, handler_headers = make_user(client, db_session, "handler", department.id)
    _, manager_headers = make_user(client, db_session, "department_manager", department.id)
    _, admin_headers = make_user(client, db_session, "administrator")
    path = f"/api/v1/staff/handlers?department_id={department.id}"
    assert client.get(path, headers=handler_headers).status_code == 403
    rows = client.get(path, headers=manager_headers).json()["items"]
    assert [row["id"] for row in rows] == [str(handler.id)]
    assert "password_hash" not in rows[0] and "email" not in rows[0]
    outside = f"/api/v1/staff/handlers?department_id={other.id}"
    assert client.get(outside, headers=manager_headers).status_code == 403
    assert client.get(outside, headers=admin_headers).json() == {"items": []}
