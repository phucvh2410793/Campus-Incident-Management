"""Assignment and acknowledgment commands. The caller commits; failures roll back the savepoint."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.auth.policy import IncidentPolicy, Principal
from app.automation.publisher import OutboxEventPublisher
from app.automation.schemas import EventType
from app.incidents.models import Incident
from app.models import Department, User
from app.rules.engine import MANUAL_QUEUE
from app.sla.policy import calculate_deadline
from app.workflow.contracts import (
    AcknowledgeRequest,
    AssignRequest,
    DispositionRequest,
    PriorityChangeRequest,
    Status,
    TransitionRequest,
    WorkflowViolation,
    validate_transition,
)
from app.workflow.models import Assignment, AuditLog, StatusHistory
from app.workflow.repository import WorkflowRepository
from app.workflow.schemas import AssignmentIncident, AssignmentResponse


def publish_public_state(
    session: Session, incident: Incident, request_id: UUID, now: datetime
) -> None:
    from app.automation.models import OutboxEvent

    event = OutboxEventPublisher(session).create_and_publish(
        EventType.INCIDENT_STATE_CHANGED,
        incident.id,
        request_id,
        occurred_at=now,
    )
    record = session.get(OutboxEvent, event.event_id)
    record.payload = {**record.payload, "public_state": incident.status}


def assignment_snapshot(incident: Incident) -> dict:
    return {
        "status": incident.status,
        "version": incident.version,
        "department_id": str(incident.department_id) if incident.department_id else None,
        "assigned_handler_id": (
            str(incident.assigned_handler_id) if incident.assigned_handler_id else None
        ),
    }


def priority_snapshot(incident: Incident) -> dict:
    deadline = incident.acknowledgment_deadline_at
    return {
        "priority": incident.priority,
        "acknowledgment_deadline_at": deadline.isoformat() if deadline else None,
        "version": incident.version,
    }


class AssignmentService:
    def __init__(self, session: Session):
        self.session = session

    def assign(
        self,
        principal: Principal,
        incident_id: UUID,
        payload: AssignRequest,
        *,
        request_id: UUID,
    ) -> AssignmentResponse:
        with self.session.begin_nested():
            incident = self.session.get(
                Incident,
                incident_id,
                populate_existing=True,
                with_for_update=True,
            )
            if incident is None:
                raise WorkflowViolation("not_found", 404)
            decision = IncidentPolicy().evaluate(principal, incident, "assign")
            if not decision.allowed:
                raise WorkflowViolation(decision.code, decision.http_status)
            if incident.version != payload.expected_version:
                raise WorkflowViolation("version_conflict", 409)
            if incident.status not in {"reported", "assigned", "in_progress"}:
                raise WorkflowViolation("invalid_transition", 409)

            # Hold shared locks so a target cannot be removed/disabled/moved
            # between validation and commit. PostgreSQL enforces these locks.
            department = self.session.scalar(
                select(Department)
                .where(Department.id == payload.department_id)
                .with_for_update(read=True)
                .execution_options(populate_existing=True)
            )
            if (
                department is None
                or not department.is_active
                or department.name.casefold()
                in {
                    "triage_queue",
                    MANUAL_QUEUE.casefold(),
                }
            ):
                raise WorkflowViolation("validation_error", 422)
            if payload.handler_id is not None:
                handler = self.session.scalar(
                    select(User)
                    .where(User.id == payload.handler_id)
                    .with_for_update(read=True)
                    .execution_options(populate_existing=True)
                )
                if (
                    handler is None
                    or not handler.is_active
                    or handler.role != "handler"
                    or handler.department_id != payload.department_id
                ):
                    raise WorkflowViolation("validation_error", 422)

            before = assignment_snapshot(incident)
            now = datetime.now(UTC)
            status = "assigned" if incident.status == "reported" else incident.status
            result = self.session.execute(
                update(Incident)
                .where(
                    Incident.id == incident_id,
                    Incident.version == payload.expected_version,
                    Incident.department_id == incident.department_id,
                    Incident.status == incident.status,
                )
                .values(
                    department_id=payload.department_id,
                    assigned_handler_id=payload.handler_id,
                    status=status,
                    triage_required=False,
                    version=Incident.version + 1,
                    assigned_at=incident.assigned_at or now,
                )
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                raise WorkflowViolation("version_conflict", 409)

            repository = WorkflowRepository(self.session)
            assignment = Assignment(
                incident_id=incident_id,
                actor_id=UUID(principal.user_id),
                department_id=payload.department_id,
                handler_id=payload.handler_id,
                reason=payload.reason,
                created_at=now,
            )
            repository.add_assignment(assignment)
            if before["status"] != status:
                repository.add_history(
                    StatusHistory(
                        incident_id=incident_id,
                        actor_id=UUID(principal.user_id),
                        from_status=before["status"],
                        to_status=status,
                        incident_version=payload.expected_version + 1,
                        reason=payload.reason,
                        visibility="public",
                        created_at=now,
                    )
                )
            self.session.refresh(incident)
            if "status" in before and before["status"] != incident.status:
                publish_public_state(self.session, incident, request_id, now)
            repository.add_audit(
                AuditLog(
                    incident_id=incident_id,
                    actor_id=UUID(principal.user_id),
                    action="incident.assigned",
                    request_id=request_id,
                    created_at=now,
                    before=before,
                    after=assignment_snapshot(incident),
                )
            )
            OutboxEventPublisher(self.session).create_and_publish(
                EventType.INCIDENT_ASSIGNED,
                incident_id,
                request_id,
                occurred_at=now,
            )
            self.session.flush()
            # Every assignment has its own history record, including reassignment
            # without a status transition (which must not fake a status_history row).
            response = AssignmentResponse(
                incident=AssignmentIncident.model_validate(incident),
                history_id=assignment.id,
            )
        return response


class AcknowledgmentService:
    def __init__(self, session: Session, *, clock: Callable[[], datetime] | None = None):
        self.session = session
        self.clock = clock or (lambda: datetime.now(UTC))

    def acknowledge(
        self,
        principal: Principal,
        incident_id: UUID,
        payload: AcknowledgeRequest,
        *,
        request_id: UUID,
    ) -> AssignmentResponse:
        """Accept assigned incidents once; caller commits the outer transaction.

        The conditional UPDATE is the concurrency boundary. PostgreSQL SLA jobs
        must lock/recheck the same incident when creating escalation (N3/W7).
        """
        with self.session.begin_nested():
            incident = self.session.get(Incident, incident_id, populate_existing=True)
            if incident is None:
                raise WorkflowViolation("not_found", 404)
            decision = IncidentPolicy().evaluate(principal, incident, "work")
            if not decision.allowed:
                raise WorkflowViolation(decision.code, decision.http_status)
            if incident.version != payload.expected_version:
                raise WorkflowViolation("version_conflict", 409)
            if incident.status != "assigned":
                raise WorkflowViolation("invalid_transition", 409)

            now = self.clock()
            if now.tzinfo is None or now.utcoffset() is None:
                raise ValueError("Acknowledgment clock must include timezone")
            now = now.astimezone(UTC)
            before = assignment_snapshot(incident)
            result = self.session.execute(
                update(Incident)
                .where(
                    Incident.id == incident_id,
                    Incident.version == payload.expected_version,
                    Incident.status == "assigned",
                    Incident.department_id == incident.department_id,
                    Incident.assigned_handler_id == incident.assigned_handler_id,
                    Incident.acknowledged_at == incident.acknowledged_at,
                )
                .values(
                    status="in_progress",
                    version=Incident.version + 1,
                    acknowledged_at=func.coalesce(Incident.acknowledged_at, now),
                )
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                raise WorkflowViolation("version_conflict", 409)

            actor_id = UUID(principal.user_id)
            history = StatusHistory(
                incident_id=incident_id,
                actor_id=actor_id,
                from_status="assigned",
                to_status="in_progress",
                incident_version=payload.expected_version + 1,
                visibility="public",
                created_at=now,
            )
            repository = WorkflowRepository(self.session)
            repository.add_history(history)
            self.session.refresh(incident)
            if "status" in before and before["status"] != incident.status:
                publish_public_state(self.session, incident, request_id, now)
            repository.add_audit(
                AuditLog(
                    incident_id=incident_id,
                    actor_id=actor_id,
                    action="incident.acknowledged",
                    request_id=request_id,
                    created_at=now,
                    before=before,
                    after=assignment_snapshot(incident),
                )
            )
            self.session.flush()
            # Same command response envelope as /assign, but this ID is a
            # real status_history row because acknowledgment changes status.
            response = AssignmentResponse(
                incident=AssignmentIncident.model_validate(incident),
                history_id=history.id,
            )
        return response


class PriorityChangeService:
    def __init__(self, session: Session):
        self.session = session

    def change(
        self,
        principal: Principal,
        incident_id: UUID,
        payload: PriorityChangeRequest,
        *,
        request_id: UUID,
    ):
        with self.session.begin_nested():
            incident = self.session.get(Incident, incident_id, populate_existing=True)

            if incident is None:
                raise WorkflowViolation("not_found", 404)

            decision = IncidentPolicy().evaluate(principal, incident, "assign")
            if not decision.allowed:
                raise WorkflowViolation(decision.code, decision.http_status)

            if incident.version != payload.expected_version:
                raise WorkflowViolation("version_conflict", 409)

            if incident.acknowledged_at is not None:
                raise WorkflowViolation("already_acknowledged", 409)

            if incident.status not in {"reported", "assigned"}:
                raise WorkflowViolation("invalid_transition", 409)

            if incident.priority == payload.priority:
                raise WorkflowViolation("priority_unchanged", 409)

            now = datetime.now(UTC)
            new_deadline = calculate_deadline(incident.reported_at, payload.priority)
            before = priority_snapshot(incident)

            result = self.session.execute(
                update(Incident)
                .where(
                    Incident.id == incident_id,
                    Incident.version == payload.expected_version,
                    Incident.acknowledged_at.is_(None),
                    Incident.status.in_(["reported", "assigned"]),
                )
                .values(
                    priority=payload.priority,
                    acknowledgment_deadline_at=new_deadline,
                    version=Incident.version + 1,
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            )

            if result.rowcount != 1:
                raise WorkflowViolation("version_conflict", 409)

            self.session.refresh(incident)
            if "status" in before and before["status"] != incident.status:
                publish_public_state(self.session, incident, request_id, now)

            WorkflowRepository(self.session).add_audit(
                AuditLog(
                    incident_id=incident_id,
                    actor_id=UUID(principal.user_id),
                    action="incident.priority_changed",
                    request_id=request_id,
                    created_at=now,
                    before=before,
                    after={
                        **priority_snapshot(incident),
                        "reason": payload.reason,
                    },
                )
            )

            OutboxEventPublisher(self.session).create_and_publish(
                EventType.INCIDENT_PRIORITY_CHANGED,
                incident_id,
                request_id,
                occurred_at=now,
            )

            self.session.flush()
            return AssignmentIncident.model_validate(incident)


class TransitionService:
    def __init__(self, session: Session):
        self.session = session

    def transition(
        self,
        principal: Principal,
        incident_id: UUID,
        payload: TransitionRequest,
        *,
        request_id: UUID,
    ) -> AssignmentResponse:
        """Apply a generic status transition; caller commits the outer transaction.

        The conditional UPDATE is the concurrency boundary, same as acknowledge.
        """
        with self.session.begin_nested():
            incident = self.session.get(Incident, incident_id, populate_existing=True)
            if incident is None:
                raise WorkflowViolation("not_found", 404)
            decision = IncidentPolicy().evaluate(principal, incident, "work")
            if not decision.allowed:
                raise WorkflowViolation(decision.code, decision.http_status)
            if incident.version != payload.expected_version:
                raise WorkflowViolation("version_conflict", 409)
            validate_transition(Status(incident.status), principal.role, payload)

            now = datetime.now(UTC)
            before = assignment_snapshot(incident)
            target = payload.target_status
            result = self.session.execute(
                update(Incident)
                .where(
                    Incident.id == incident_id,
                    Incident.version == payload.expected_version,
                    Incident.status == incident.status,
                )
                .values(
                    status=target.value,
                    version=Incident.version + 1,
                    resolved_at=now if target == Status.RESOLVED else Incident.resolved_at,
                    closed_at=now if target == Status.CLOSED else Incident.closed_at,
                )
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                raise WorkflowViolation("version_conflict", 409)

            actor_id = UUID(principal.user_id)
            history = StatusHistory(
                incident_id=incident_id,
                actor_id=actor_id,
                from_status=before["status"],
                to_status=target.value,
                incident_version=payload.expected_version + 1,
                reason=payload.reason,
                resolution=payload.resolution,
                visibility="public",
                created_at=now,
            )
            repository = WorkflowRepository(self.session)
            repository.add_history(history)
            self.session.refresh(incident)
            if "status" in before and before["status"] != incident.status:
                publish_public_state(self.session, incident, request_id, now)
            repository.add_audit(
                AuditLog(
                    incident_id=incident_id,
                    actor_id=actor_id,
                    action="incident.transition",
                    request_id=request_id,
                    created_at=now,
                    before=before,
                    after=assignment_snapshot(incident),
                )
            )
            self.session.flush()
            response = AssignmentResponse(
                incident=AssignmentIncident.model_validate(incident),
                history_id=history.id,
            )
        return response


class DispositionService:
    def __init__(self, session: Session):
        self.session = session

    def disposition(
        self,
        principal: Principal,
        incident_id: UUID,
        payload: DispositionRequest,
        *,
        request_id: UUID,
    ) -> AssignmentResponse:
        """Close an incident as duplicate/invalid; caller commits the outer transaction.

        The incident is closed, never deleted. The conditional UPDATE is the
        concurrency boundary, same as acknowledge and transition.
        """
        with self.session.begin_nested():
            incident = self.session.get(Incident, incident_id, populate_existing=True)
            if incident is None:
                raise WorkflowViolation("not_found", 404)
            decision = IncidentPolicy().evaluate(principal, incident, "work")
            if not decision.allowed:
                raise WorkflowViolation(decision.code, decision.http_status)
            if incident.version != payload.expected_version:
                raise WorkflowViolation("version_conflict", 409)
            if principal.role not in {"department_manager", "administrator"}:
                raise WorkflowViolation("forbidden", 403)
            if incident.status == "closed":
                raise WorkflowViolation("invalid_transition", 409)
            if payload.kind == "duplicate":
                if payload.duplicate_of_id == incident_id:
                    raise WorkflowViolation("validation_error", 422)
                original = self.session.get(Incident, payload.duplicate_of_id)
                if original is None:
                    raise WorkflowViolation("validation_error", 422)

            now = datetime.now(UTC)
            before = assignment_snapshot(incident)
            result = self.session.execute(
                update(Incident)
                .where(
                    Incident.id == incident_id,
                    Incident.version == payload.expected_version,
                    Incident.status == incident.status,
                )
                .values(
                    status="closed",
                    version=Incident.version + 1,
                    closed_at=now,
                )
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                raise WorkflowViolation("version_conflict", 409)

            actor_id = UUID(principal.user_id)
            history = StatusHistory(
                incident_id=incident_id,
                actor_id=actor_id,
                from_status=before["status"],
                to_status="closed",
                incident_version=payload.expected_version + 1,
                reason=payload.reason,
                visibility="public",
                created_at=now,
            )
            repository = WorkflowRepository(self.session)
            repository.add_history(history)
            self.session.refresh(incident)
            if "status" in before and before["status"] != incident.status:
                publish_public_state(self.session, incident, request_id, now)
            after = assignment_snapshot(incident)
            after["disposition"] = payload.kind
            after["duplicate_of_id"] = (
                str(payload.duplicate_of_id) if payload.duplicate_of_id else None
            )
            repository.add_audit(
                AuditLog(
                    incident_id=incident_id,
                    actor_id=actor_id,
                    action="incident.disposition",
                    request_id=request_id,
                    created_at=now,
                    before=before,
                    after=after,
                )
            )
            self.session.flush()
            response = AssignmentResponse(
                incident=AssignmentIncident.model_validate(incident),
                history_id=history.id,
            )
        return response
