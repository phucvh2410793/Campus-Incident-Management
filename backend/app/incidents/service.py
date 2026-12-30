"""Create incidents and read them within the caller's record scope."""

import base64
import binascii
import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import String, and_, cast, func, or_, select, text, tuple_, update
from sqlalchemy.orm import Session

from app.admin.models import IncidentCategory, Location
from app.auth.policy import IncidentPolicy, Principal
from app.auth.seed_demo import DEMO_DEPARTMENTS
from app.automation.publisher import OutboxEventPublisher
from app.automation.schemas import EventType
from app.incidents.experience_models import IncidentDraft, InformationRequest
from app.incidents.models import IdempotencyRecord, Incident
from app.incidents.schemas import (
    LEGACY_CATEGORIES,
    GeneralReportCreate,
    ManualTriageRequest,
    ReportCreateRequest,
)
from app.models import Department
from app.rules.engine import MANUAL_QUEUE, evaluate_rule_version
from app.rules.models import RuleEvaluation, RuleVersion
from app.sla.policy import calculate_deadline
from app.workflow.contracts import WorkflowViolation
from app.workflow.models import AuditLog
from app.workflow.repository import WorkflowRepository


class IdempotencyKeyConflict(Exception):
    pass


def _active_routing_department(db, name, rule_version=None, rule_id=None):
    """Resolve a saved target by ID, with a legacy name fallback."""
    if rule_version is not None and rule_id is not None:
        for rule in rule_version.rules:
            if rule["rule_id"] == rule_id and rule.get("department_id"):
                department = db.get(Department, UUID(rule["department_id"]))
                return department if department is not None and department.is_active else None
    for department_id, legacy_name in DEMO_DEPARTMENTS:
        if name == legacy_name:
            department = db.get(Department, department_id)
            if department is not None:
                return department if department.is_active else None
    return db.scalar(
        select(Department).where(Department.name == name, Department.is_active.is_(True))
    )


def visible_incidents(principal: Principal):
    """Use the shared incident policy before filtering or pagination."""
    return IncidentPolicy().visible_clause(principal)


def encode_cursor(incident: Incident) -> str:
    payload = json.dumps(
        [incident.reported_at.isoformat(), str(incident.id)], separators=(",", ":")
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        if len(cursor) > 512 or not cursor:
            raise ValueError
        data = base64.b64decode(
            cursor + "=" * (-len(cursor) % 4),
            altchars=b"-_",
            validate=True,
        )
        timestamp, incident_id = json.loads(data)
        timestamp = datetime.fromisoformat(timestamp)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError
        return timestamp, UUID(incident_id)
    except (ValueError, TypeError, UnicodeDecodeError, binascii.Error) as exc:
        raise ValueError("Invalid cursor") from exc


def overdue_condition(now: datetime):
    return and_(
        Incident.acknowledgment_deadline_at.is_not(None),
        Incident.acknowledged_at.is_(None),
        Incident.acknowledgment_deadline_at < now,
    )


def list_incidents(
    db: Session,
    principal: Principal,
    *,
    limit: int,
    cursor: str | None,
    status: str | None,
    category: str | None,
    priority: str | None,
    department_id: UUID | None,
    triage_required: bool | None,
    overdue: bool | None,
    now: datetime,
    handler_id: UUID | None = None,
    reported_from: datetime | None = None,
    reported_before: datetime | None = None,
    queue: str | None = None,
    reporter_id: UUID | None = None,
    search: str | None = None,
) -> tuple[list[Incident], str | None]:
    query = select(Incident).where(visible_incidents(principal))

    for column, value in (
        (Incident.status, status),
        (Incident.category, category),
        (Incident.priority, priority),
        (Incident.department_id, department_id),
        (Incident.triage_required, triage_required),
        (Incident.assigned_handler_id, handler_id),
        (Incident.reporter_id, reporter_id),
    ):
        if value is not None:
            query = query.where(column == value)

    if search and (term := search.strip().lower()):
        query = query.where(
            or_(
                func.lower(Incident.title).contains(term, autoescape=True),
                cast(Incident.id, String).contains(term, autoescape=True),
                func.lower(Incident.building).contains(term, autoescape=True),
            )
        )

    if overdue is not None:
        condition = overdue_condition(now)
        query = query.where(condition if overdue else ~condition)

    if reported_from is not None:
        query = query.where(Incident.reported_at >= reported_from)
    if reported_before is not None:
        query = query.where(Incident.reported_at < reported_before)
    if queue == "unassigned":
        query = query.where(
            Incident.assigned_handler_id.is_(None), Incident.status.in_(("reported", "assigned"))
        )
    elif queue == "awaiting_information":
        query = query.where(
            Incident.status.not_in(("resolved", "closed")),
            select(InformationRequest.id)
            .where(
                InformationRequest.incident_id == Incident.id,
                InformationRequest.replied_at.is_(None),
            )
            .exists(),
        )

    if cursor is not None:
        query = query.where(
            tuple_(Incident.reported_at, Incident.id) < tuple_(*decode_cursor(cursor))
        )

    rows = db.scalars(
        query.order_by(
            Incident.reported_at.desc(),
            Incident.id.desc(),
        ).limit(limit + 1)
    ).all()

    return (
        rows[:limit],
        encode_cursor(rows[limit - 1]) if len(rows) > limit else None,
    )


def create_incident(
    db: Session,
    reporter_id: UUID,
    key: UUID,
    payload: ReportCreateRequest,
    request_id: UUID,
    draft_version: int | None = None,
) -> tuple[Incident, bool]:
    body = payload.model_dump(mode="json")
    if draft_version is not None:
        body = {"report": body, "draft_version": draft_version}
    fingerprint = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    lock_bytes = hashlib.sha256(reporter_id.bytes + key.bytes).digest()[:8]
    lock_id = int.from_bytes(lock_bytes, "big", signed=True)

    try:
        db.execute(
            text("SELECT pg_advisory_xact_lock(:lock_id)"),
            {"lock_id": lock_id},
        )
        now = datetime.now(UTC)

        # Preserve idempotency: do not evaluate or save history twice.
        record = db.get(IdempotencyRecord, (reporter_id, key))

        if record is not None and record.expires_at > now:
            if record.request_fingerprint != fingerprint:
                raise IdempotencyKeyConflict

            incident = db.get(Incident, record.incident_id)
            if incident is None:
                raise RuntimeError("Idempotency record refers to a missing incident")

            return incident, False

        if record is not None:
            db.delete(record)
            db.flush()

        # The draft ID is the idempotency key for this submission. Lock the
        # matching revision until the incident and outbox are committed.
        if draft_version is not None:
            draft = db.scalar(
                select(IncidentDraft)
                .where(
                    IncidentDraft.owner_id == reporter_id,
                    IncidentDraft.id == key,
                    IncidentDraft.version == draft_version,
                )
                .with_for_update()
            )
            if draft is None:
                raise WorkflowViolation("draft_conflict", 409)
            db.delete(draft)

        general = isinstance(payload, GeneralReportCreate)
        category_id = payload.category_id if general else payload.category
        category = db.scalar(
            select(IncidentCategory)
            .where(IncidentCategory.code == category_id)
            .with_for_update(read=True)
        )
        if category is None or not category.is_active:
            raise WorkflowViolation("invalid_category", 422)
        location_status = None
        location_id = None
        if general:
            if category_id in LEGACY_CATEGORIES:
                raise WorkflowViolation("invalid_category", 422)
            location_status, location_id = payload.location_status, payload.location_id
            if location_id is not None:
                location = db.scalar(
                    select(Location).where(Location.code == location_id).with_for_update(read=True)
                )
                if location is None or not location.is_active:
                    raise WorkflowViolation("invalid_location", 422)
                building = location.name
            else:
                building = "Chưa rõ" if location_status == "unknown" else "Không áp dụng"
            answers = payload.answers
        else:
            building = payload.building
            answers = payload.answers.model_dump(mode="json")

        # Evaluate against the currently active RuleVersion rather than a hardcoded version.
        rule_version = db.scalar(
            select(RuleVersion)
            .where(RuleVersion.is_active.is_(True))
            .order_by(RuleVersion.created_at.desc(), RuleVersion.id.desc())
            .limit(1)
        )
        if rule_version is None:
            raise WorkflowViolation("rule_version_not_found", 409)

        result = evaluate_rule_version(category_id, answers, rule_version)

        # Resolve target department safely:
        # 1. If a rule matched, look up its active department.
        # 2. If no rule matched (triage_required) and the category has an active
        #    explicit default_department_id, route there while retaining triage_required=True.
        # 3. Otherwise fall back to the active manual triage queue instead of crashing with 500.
        department: Department | None = None
        if not result.triage_required:
            department = _active_routing_department(
                db, result.department, rule_version, result.rule_id
            )
            if department is None:
                result = result.model_copy(
                    update={
                        "department": MANUAL_QUEUE,
                        "triage_required": True,
                        "reason": (
                            f"{result.reason} "
                            "(Bộ phận mặc định chưa khả dụng; chuyển phân loại thủ công)"
                        ),
                    }
                )
        elif category.default_department_id is not None:
            candidate_dept = db.get(Department, category.default_department_id)
            if candidate_dept is not None and candidate_dept.is_active:
                department = candidate_dept
                result = result.model_copy(update={"department": candidate_dept.name})

        if department is None:
            department = _active_routing_department(db, MANUAL_QUEUE)
        if department is None:
            raise WorkflowViolation("department_not_found", 409)

        result = result.model_copy(update={"department": department.name})
        evaluation_data = result.model_dump(mode="json")
        incident = Incident(
            reporter_id=reporter_id,
            category=category_id,
            category_label=category.name,
            location_status=location_status,
            location_id=location_id,
            title=payload.title,
            description=payload.description,
            building=building,
            location_detail=payload.location_detail,
            observed_at=(
                datetime.fromisoformat(payload.observed_at.replace("Z", "+00:00"))
                if payload.observed_at
                else None
            ),
            answers=answers,
            reported_at=now,
            severity=result.severity,
            priority=result.priority,
            acknowledgment_deadline_at=(
                calculate_deadline(now, result.priority) if result.priority is not None else None
            ),
            department_id=department.id,
            triage_required=result.triage_required,
            rule_evaluation=evaluation_data,
        )

        db.add(incident)
        db.flush()

        # Save the initial rule evaluation for W9 history.
        db.add(
            RuleEvaluation(
                incident_id=incident.id,
                rule_version_id=rule_version.id,
                rule_id=result.rule_id,
                severity=result.severity,
                priority=result.priority,
                department=result.department,
                reason=result.reason,
                triage_required=result.triage_required,
                safety_flags=list(result.safety_flags),
            )
        )

        db.add(
            IdempotencyRecord(
                user_id=reporter_id,
                key=key,
                request_fingerprint=fingerprint,
                incident_id=incident.id,
                created_at=now,
                expires_at=now + timedelta(hours=24),
            )
        )

        OutboxEventPublisher(db).create_and_publish(
            EventType.INCIDENT_REPORTED,
            incident.id,
            request_id,
            occurred_at=now,
        )

        db.commit()
        return incident, True

    except Exception:
        db.rollback()
        raise


def get_rule_evaluation_history(db, principal, incident_id):
    incident = db.scalar(
        select(Incident).where(
            Incident.id == incident_id,
            visible_incidents(principal),
        )
    )

    if incident is None:
        raise WorkflowViolation("not_found", 404)

    return db.scalars(
        select(RuleEvaluation)
        .where(RuleEvaluation.incident_id == incident_id)
        .order_by(
            RuleEvaluation.evaluated_at.asc(),
            RuleEvaluation.id.asc(),
        )
    ).all()


def manual_triage(
    db,
    principal,
    incident_id,
    payload: ManualTriageRequest,
    request_id,
):
    with db.begin_nested():
        incident = db.get(
            Incident,
            incident_id,
            populate_existing=True,
            with_for_update=True,
        )

        if incident is None:
            raise WorkflowViolation("not_found", 404)

        decision = IncidentPolicy().evaluate(principal, incident, "work")
        if not decision.allowed:
            raise WorkflowViolation(decision.code, decision.http_status)

        if incident.version != payload.expected_version:
            raise WorkflowViolation("version_conflict", 409)

        if incident.status in {"resolved", "closed"}:
            raise WorkflowViolation("invalid_transition", 409)

        department = db.scalar(
            select(Department)
            .where(Department.id == payload.department_id)
            .with_for_update(read=True)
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

        # Preserve the rule version associated with the existing evaluation.
        current_evaluation = incident.rule_evaluation or {}
        version_name = current_evaluation.get("rule_version", "demo-v1")

        rule_version = db.scalar(select(RuleVersion).where(RuleVersion.version == version_name))

        if rule_version is None:
            raise WorkflowViolation("rule_version_not_found", 409)

        now = datetime.now(UTC)
        actor_id = UUID(principal.user_id)

        old_department_id = incident.department_id

        before = {
            "department_id": str(old_department_id) if old_department_id else None,
            "severity": incident.severity,
            "priority": incident.priority,
            "triage_required": incident.triage_required,
            "version": incident.version,
        }

        result = db.execute(
            update(Incident)
            .where(
                Incident.id == incident_id,
                Incident.version == payload.expected_version,
            )
            .values(
                department_id=department.id,
                assigned_handler_id=(
                    None if old_department_id != department.id else incident.assigned_handler_id
                ),
                severity=payload.severity,
                priority=payload.priority,
                acknowledgment_deadline_at=calculate_deadline(
                    incident.reported_at,
                    payload.priority,
                ),
                triage_required=False,
                rule_evaluation={
                    "rule_id": None,
                    "rule_version": version_name,
                    "severity": payload.severity,
                    "priority": payload.priority,
                    "department": department.name,
                    "reason": payload.reason,
                    "triage_required": False,
                    "safety_flags": [],
                    "manual": True,
                },
                version=Incident.version + 1,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )

        if result.rowcount != 1:
            raise WorkflowViolation("version_conflict", 409)

        db.add(
            RuleEvaluation(
                incident_id=incident_id,
                rule_version_id=rule_version.id,
                rule_id=None,
                severity=payload.severity,
                priority=payload.priority,
                department=department.name,
                reason=f"Manual triage: {payload.reason}",
                triage_required=False,
                safety_flags=[],
            )
        )

        db.flush()
        db.refresh(incident)

        after = {
            "department_id": str(incident.department_id),
            "severity": incident.severity,
            "priority": incident.priority,
            "triage_required": incident.triage_required,
            "version": incident.version,
            "reason": payload.reason,
            "manual": True,
        }

        WorkflowRepository(db).add_audit(
            AuditLog(
                incident_id=incident_id,
                actor_id=actor_id,
                action="incident.manual_triage",
                request_id=request_id,
                created_at=now,
                before=before,
                after=after,
            )
        )

        db.flush()

    return incident


def reevaluate_incident(
    db,
    principal,
    incident_id,
    expected_version,
    request_id,
):
    if principal.role != "administrator":
        raise WorkflowViolation("forbidden", 403)

    with db.begin_nested():
        incident = db.get(
            Incident,
            incident_id,
            populate_existing=True,
            with_for_update=True,
        )

        if incident is None:
            raise WorkflowViolation("not_found", 404)

        if incident.version != expected_version:
            raise WorkflowViolation("version_conflict", 409)

        if incident.status in {"resolved", "closed"}:
            raise WorkflowViolation("invalid_transition", 409)

        rule_version = db.scalar(
            select(RuleVersion)
            .where(RuleVersion.is_active.is_(True))
            .order_by(RuleVersion.created_at.desc())
            .limit(1)
        )

        if rule_version is None:
            raise WorkflowViolation("rule_version_not_found", 409)

        result = evaluate_rule_version(
            incident.category,
            incident.answers or {},
            rule_version,
        )

        department = _active_routing_department(db, result.department, rule_version, result.rule_id)
        if department is None:
            department = _active_routing_department(db, MANUAL_QUEUE)
            result = result.model_copy(update={"triage_required": True})
        if department is None:
            raise WorkflowViolation("department_not_found", 409)
        result = result.model_copy(update={"department": department.name})

        now = datetime.now(UTC)
        actor_id = UUID(principal.user_id)

        old_department_id = incident.department_id
        new_department_id = department.id

        before = {
            "department_id": str(old_department_id) if old_department_id else None,
            "severity": incident.severity,
            "priority": incident.priority,
            "triage_required": incident.triage_required,
            "version": incident.version,
        }

        changed_department = old_department_id != new_department_id

        update_result = db.execute(
            update(Incident)
            .where(
                Incident.id == incident_id,
                Incident.version == expected_version,
            )
            .values(
                department_id=new_department_id,
                assigned_handler_id=(None if changed_department else incident.assigned_handler_id),
                severity=result.severity,
                priority=result.priority,
                acknowledgment_deadline_at=(
                    calculate_deadline(incident.reported_at, result.priority)
                    if result.priority is not None
                    else None
                ),
                triage_required=result.triage_required,
                rule_evaluation=result.model_dump(),
                version=Incident.version + 1,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )

        if update_result.rowcount != 1:
            raise WorkflowViolation("version_conflict", 409)

        db.add(
            RuleEvaluation(
                incident_id=incident_id,
                rule_version_id=rule_version.id,
                rule_id=result.rule_id,
                severity=result.severity,
                priority=result.priority,
                department=result.department,
                reason=result.reason,
                triage_required=result.triage_required,
                safety_flags=list(result.safety_flags),
            )
        )

        db.flush()
        db.refresh(incident)

        after = {
            "department_id": str(incident.department_id),
            "severity": incident.severity,
            "priority": incident.priority,
            "triage_required": incident.triage_required,
            "version": incident.version,
            "department_changed": changed_department,
        }

        WorkflowRepository(db).add_audit(
            AuditLog(
                incident_id=incident_id,
                actor_id=actor_id,
                action="incident.rule_re_evaluated",
                request_id=request_id,
                created_at=now,
                before=before,
                after=after,
            )
        )

        db.flush()

    return incident
