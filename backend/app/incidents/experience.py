"""Owner-scoped drafts and versioned incident feedback."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert

from app.admin.models import Location
from app.auth.policy import DraftPolicy, IncidentPolicy
from app.automation.inbox import InboxService
from app.automation.repository import OutboxRepository
from app.automation.schemas import EventEnvelope, EventType
from app.incidents.experience_models import IncidentDraft, InformationRequest
from app.incidents.models import Incident
from app.incidents.router import CurrentPrincipal, DbSession, IncidentRoute, RequestId
from app.incidents.schemas import LocationCode, LocationStatus
from app.models import User
from app.workflow.contracts import WorkflowViolation
from app.workflow.models import AuditLog

router = APIRouter(
    prefix="/api/v1/incidents", tags=["reporter experience"], route_class=IncidentRoute
)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DraftPayload(Input):
    category: str = Field(max_length=64)
    title: str = Field(max_length=120)
    building: str = Field(max_length=120)
    location_detail: str = Field(max_length=200)
    description: str = Field(max_length=2000)
    observed_at: str = Field(max_length=40)
    answers: dict[str, JsonValue] = Field(max_length=20)
    location_status: Literal["known", "unknown", "not_applicable"] = "unknown"


class DraftWrite(Input):
    expected_version: int | None = Field(ge=1)
    expected_id: UUID | None = None
    payload: DraftPayload


class DraftView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    owner_id: UUID
    version: int
    updated_at: datetime
    payload: DraftPayload


@router.get("/drafts/current", response_model=DraftView)
def get_draft(db: DbSession, principal: CurrentPrincipal):
    scope = DraftPolicy().visible_clause(principal, IncidentDraft.owner_id)
    draft = db.scalar(select(IncidentDraft).where(scope))
    if draft is None:
        raise WorkflowViolation("not_found", 404)
    return draft


@router.put("/drafts/current", response_model=DraftView)
def put_draft(body: DraftWrite, db: DbSession, principal: CurrentPrincipal):
    if len(body.payload.model_dump_json().encode("utf-8")) > 16_384:
        raise WorkflowViolation("validation_error", 422)
    scope = DraftPolicy().visible_clause(principal, IncidentDraft.owner_id)
    if body.expected_id is not None:
        if body.expected_version is None:
            raise WorkflowViolation("validation_error", 422)
        scope = scope & (IncidentDraft.id == body.expected_id)
    now = datetime.now(UTC)
    payload = body.payload.model_dump(mode="json")
    if body.expected_version is None:
        stmt = (
            insert(IncidentDraft)
            .values(owner_id=UUID(principal.user_id), version=1, updated_at=now, payload=payload)
            .on_conflict_do_nothing(index_elements=[IncidentDraft.owner_id])
        )
    else:
        stmt = (
            update(IncidentDraft)
            .where(scope, IncidentDraft.version == body.expected_version)
            .values(version=IncidentDraft.version + 1, updated_at=now, payload=payload)
        )
    draft = db.scalar(stmt.returning(IncidentDraft))
    if draft is None:
        raise WorkflowViolation("draft_conflict", 409)
    result = DraftView.model_validate(draft)
    db.commit()
    return result


@router.delete("/drafts/current", status_code=204)
def delete_draft(
    db: DbSession,
    principal: CurrentPrincipal,
    expected_version: int,
    expected_id: UUID | None = None,
):
    scope = DraftPolicy().visible_clause(principal, IncidentDraft.owner_id)
    target = scope if expected_id is None else scope & (IncidentDraft.id == expected_id)
    deleted = db.execute(
        delete(IncidentDraft).where(target, IncidentDraft.version == expected_version)
    ).rowcount
    if not deleted and db.scalar(select(IncidentDraft.id).where(scope)) is not None:
        raise WorkflowViolation("draft_conflict", 409)
    db.commit()
    return Response(status_code=204)


class VersionedText(Input):
    expected_version: int = Field(ge=1)
    text: str = Field(min_length=3, max_length=1000)


class ConfirmationInput(Input):
    expected_version: int = Field(ge=1)
    decision: Literal["confirmed", "disagreed"]
    note: str | None = Field(default=None, max_length=1000)


class InfoView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    incident_id: UUID
    prompt: str
    requested_by: UUID
    requested_by_name: str | None = None
    requested_at: datetime
    status: Literal["open", "answered"]
    reply_text: str | None
    replied_at: datetime | None


class ConfirmationView(BaseModel):
    status: Literal["pending", "confirmed", "disagreed"] = "pending"
    note: str | None = None
    updated_at: datetime | None = None


class LocationCorrectionInput(Input):
    expected_version: int = Field(ge=1)
    building: str | None = Field(default=None, min_length=1, max_length=120)
    location_id: LocationCode | None = None
    location_detail: str | None = Field(default=None, max_length=200)
    reason: str = Field(min_length=3, max_length=1000)


class LocationView(BaseModel):
    incident_id: UUID
    building: str
    location_detail: str | None
    version: int
    location_id: str | None = None
    location_status: LocationStatus | None = None


class FeedbackView(BaseModel):
    incident_id: UUID
    info_requests: list[InfoView]
    resolution_confirmation: ConfirmationView


def scoped_incident(db, principal, incident_id, *, version=None):
    policy = IncidentPolicy()
    query = select(Incident).where(Incident.id == incident_id, policy.visible_clause(principal))
    incident = db.scalar(query.with_for_update() if version is not None else query)
    if incident is None:
        raise WorkflowViolation("not_found", 404)
    if version is not None and incident.version != version:
        raise WorkflowViolation("version_conflict", 409)
    return incident


def confirmation_for(incident):
    record = incident.resolution_confirmation or {}
    resolved = incident.resolved_at.isoformat() if incident.resolved_at else None
    return ConfirmationView.model_validate(record if record.get("resolution") == resolved else {})


def record_feedback(db, principal, incident, request_id, action, event_type, detail_id=None):
    before = incident.version
    incident.version += 1
    db.add(
        AuditLog(
            incident_id=incident.id,
            actor_id=UUID(principal.user_id),
            action=action,
            request_id=request_id,
            before={"version": before},
            after={
                "version": incident.version,
                "information_request_id": str(detail_id) if detail_id else None,
            },
        )
    )
    event = OutboxRepository(db).save_event(
        EventEnvelope(event_type=event_type, incident_id=incident.id, request_id=request_id)
    )
    event.payload = {**event.payload, "actor_id": principal.user_id}
    InboxService(db).materialize_outbox_event(event)
    db.commit()


@router.get("/{incident_id}/feedback", response_model=FeedbackView)
def get_feedback(incident_id: UUID, db: DbSession, principal: CurrentPrincipal):
    incident = scoped_incident(db, principal, incident_id)
    requests = db.execute(
        select(InformationRequest, User.display_name)
        .join(User, User.id == InformationRequest.requested_by)
        .where(InformationRequest.incident_id == incident_id)
        .order_by(InformationRequest.requested_at, InformationRequest.id)
    )
    return FeedbackView(
        incident_id=incident_id,
        info_requests=[
            InfoView.model_validate(item).model_copy(update={"requested_by_name": name})
            for item, name in requests
        ],
        resolution_confirmation=confirmation_for(incident),
    )


@router.post("/{incident_id}/info-requests", response_model=InfoView, status_code=201)
def request_information(
    incident_id: UUID,
    body: VersionedText,
    db: DbSession,
    principal: CurrentPrincipal,
    request_id: RequestId,
):
    incident = scoped_incident(db, principal, incident_id, version=body.expected_version)
    if not IncidentPolicy().can_operate(principal, incident):
        raise WorkflowViolation("forbidden", 403)
    if incident.status in {"resolved", "closed"}:
        raise WorkflowViolation("invalid_transition", 409)
    item = InformationRequest(
        id=uuid4(),
        incident_id=incident.id,
        prompt=body.text,
        requested_by=UUID(principal.user_id),
        requested_at=datetime.now(UTC),
    )
    db.add(item)
    result = InfoView.model_validate(item)
    record_feedback(
        db,
        principal,
        incident,
        request_id,
        "information_requested",
        EventType.INFORMATION_REQUESTED,
        item.id,
    )
    return result


@router.post("/{incident_id}/info-requests/{request_id}/reply", response_model=InfoView)
def reply_information(
    incident_id: UUID,
    request_id: UUID,
    body: VersionedText,
    db: DbSession,
    principal: CurrentPrincipal,
    correlation_id: RequestId,
):
    incident = scoped_incident(db, principal, incident_id, version=body.expected_version)
    if str(incident.reporter_id) != principal.user_id:
        raise WorkflowViolation("forbidden", 403)
    item = db.get(InformationRequest, request_id)
    if item is None or item.incident_id != incident_id:
        raise WorkflowViolation("not_found", 404)
    if item.replied_at is not None or incident.status in {"resolved", "closed"}:
        raise WorkflowViolation("invalid_transition", 409)
    item.reply_text = body.text
    item.replied_at = datetime.now(UTC)
    result = InfoView.model_validate(item)
    record_feedback(
        db,
        principal,
        incident,
        correlation_id,
        "information_replied",
        EventType.INFORMATION_REPLIED,
        item.id,
    )
    return result


@router.post("/{incident_id}/resolution-confirmation", response_model=ConfirmationView)
def confirm_resolution(
    incident_id: UUID,
    body: ConfirmationInput,
    db: DbSession,
    principal: CurrentPrincipal,
    request_id: RequestId,
):
    incident = scoped_incident(db, principal, incident_id, version=body.expected_version)
    if str(incident.reporter_id) != principal.user_id:
        raise WorkflowViolation("forbidden", 403)
    if incident.status != "resolved" or incident.resolved_at is None:
        raise WorkflowViolation("invalid_transition", 409)
    if confirmation_for(incident).status != "pending":
        raise WorkflowViolation("invalid_transition", 409)
    if body.decision == "disagreed" and len(body.note or "") < 5:
        raise WorkflowViolation("validation_error", 422)
    result = ConfirmationView(status=body.decision, note=body.note, updated_at=datetime.now(UTC))
    incident.resolution_confirmation = {
        **result.model_dump(mode="json"),
        "resolution": incident.resolved_at.isoformat(),
    }
    record_feedback(
        db,
        principal,
        incident,
        request_id,
        f"resolution_{body.decision}",
        EventType.RESOLUTION_FEEDBACK,
    )
    return result


@router.post("/{incident_id}/location-correction", response_model=LocationView)
def correct_location(
    incident_id: UUID,
    body: LocationCorrectionInput,
    db: DbSession,
    principal: CurrentPrincipal,
    request_id: RequestId,
):
    incident = scoped_incident(db, principal, incident_id, version=body.expected_version)
    is_reporter = str(incident.reporter_id) == principal.user_id
    if not is_reporter and not IncidentPolicy().can_operate(principal, incident):
        raise WorkflowViolation("forbidden", 403)
    if incident.status in {"resolved", "closed"}:
        raise WorkflowViolation("invalid_transition", 409)
    before = {
        "version": incident.version,
        "building": incident.building,
        "location_detail": incident.location_detail,
    }
    if incident.location_status is not None:
        # General reports use catalog codes. Accept the old building field as a code, too.
        location = db.scalar(
            select(Location)
            .where(
                Location.code == (body.location_id or body.building), Location.is_active.is_(True)
            )
            .with_for_update(read=True)
        )
        if location is None:
            raise WorkflowViolation("invalid_location", 422)
        before.update(location_id=incident.location_id, location_status=incident.location_status)
        incident.building = location.name
        incident.location_id = location.code
        incident.location_status = "known"
    else:
        if body.building is None or body.location_id is not None:
            raise WorkflowViolation("invalid_location", 422)
        incident.building = body.building
    incident.location_detail = body.location_detail
    incident.version += 1
    after = {
        "version": incident.version,
        "building": incident.building,
        "location_detail": incident.location_detail,
        "reason": body.reason,
    }
    if incident.location_status is not None:
        after.update(location_id=incident.location_id, location_status=incident.location_status)
    db.add(
        AuditLog(
            incident_id=incident.id,
            actor_id=UUID(principal.user_id),
            action="location_corrected",
            request_id=request_id,
            before=before,
            after=after,
        )
    )
    InboxService(db).materialize_for_incident(
        event_id=uuid4(),
        event_type=EventType.LOCATION_CORRECTED,
        incident=incident,
        occurred_at=datetime.now(UTC),
        metadata={"actor_id": principal.user_id},
    )
    result = LocationView(
        incident_id=incident.id,
        building=incident.building,
        location_detail=incident.location_detail,
        version=incident.version,
        location_id=incident.location_id,
        location_status=incident.location_status,
    )
    db.commit()
    return result
