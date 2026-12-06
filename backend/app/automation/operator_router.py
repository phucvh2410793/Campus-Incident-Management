"""Browser-facing automation inspection. Never exposes internal service credentials."""

from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin.models import AdminAuditLog
from app.auth.dependencies import get_db
from app.auth.policy import require_roles
from app.automation.models import Notification, OutboxEvent
from app.automation.repository import OutboxRepository
from app.automation.webhook import sanitize_error_message
from app.incidents.models import Incident
from app.models import User

router = APIRouter(prefix="/api/v1/automation", tags=["automation-operations"])
Operator = Annotated[User, Depends(require_roles("administrator", "department_manager"))]
Database = Annotated[Session, Depends(get_db)]


def event_summary(event: OutboxEvent, incident: Incident) -> dict:
    return {
        "id": str(event.id),
        "event_type": event.event_type,
        "incident_id": str(incident.id),
        "incident_title": incident.title,
        "department_id": str(incident.department_id) if incident.department_id else None,
        "status": event.status,
        "attempt_count": event.attempt_count,
        "max_attempts": event.max_attempts,
        "occurred_at": event.occurred_at,
        "error_message": sanitize_error_message(event.error_message)
        if event.error_message
        else None,
    }


@router.get("/outbox")
def outbox(actor: Operator, db: Database):
    if actor.role != "administrator" and actor.department_id is None:
        raise HTTPException(status_code=403, detail="Department required")
    query = select(OutboxEvent, Incident).join(Incident, Incident.id == OutboxEvent.incident_id)
    if actor.role != "administrator":
        query = query.where(Incident.department_id == actor.department_id)
    rows = db.execute(query.order_by(OutboxEvent.occurred_at.desc(), OutboxEvent.id).limit(100))
    return {"items": [event_summary(event, incident) for event, incident in rows]}


@router.get("/notifications")
def notifications(actor: Operator, db: Database):
    if actor.role != "administrator" and actor.department_id is None:
        raise HTTPException(status_code=403, detail="Department required")
    query = (
        select(Notification, Incident)
        .join(OutboxEvent, Notification.event_id == OutboxEvent.id)
        .join(Incident, Incident.id == OutboxEvent.incident_id)
    )
    if actor.role != "administrator":
        query = query.where(Incident.department_id == actor.department_id)
    rows = db.execute(query.order_by(Notification.created_at.desc(), Notification.id).limit(100))
    return {
        "items": [
            {
                "id": str(n.id),
                "event_id": str(n.event_id),
                "kind": n.kind,
                "status": n.status,
                "created_at": n.created_at,
                "incident_id": str(i.id),
                "error_message": sanitize_error_message(n.error_message)
                if n.error_message
                else None,
            }
            for n, i in rows
        ]
    }


class RetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=5, max_length=1000)


@router.post("/outbox/{event_id}/retry", status_code=202)
def retry(
    event_id: UUID,
    payload: RetryRequest,
    actor: Annotated[User, Depends(require_roles("administrator"))],
    db: Database,
):
    if len(payload.reason.strip()) < 5:
        raise HTTPException(status_code=422, detail="A retry reason is required")
    event = db.scalar(select(OutboxEvent).where(OutboxEvent.id == event_id).with_for_update())
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    incident = db.get(Incident, event.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    if event.status != "failed":
        raise HTTPException(status_code=409, detail="Only failed events can be retried")
    before = {"status": event.status, "attempt_count": event.attempt_count}
    OutboxRepository(db).retry_event_admin(event_id, payload.reason)
    db.add(
        AdminAuditLog(
            actor_id=actor.id,
            action="automation.event_retry",
            target_type="outbox_event",
            target_id=event_id,
            request_id=uuid4(),
            before=before,
            after={"status": event.status, "reason": sanitize_error_message(payload.reason)},
        )
    )
    result = event_summary(event, incident)
    db.commit()
    return result
