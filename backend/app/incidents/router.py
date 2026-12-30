"""Incident creation and scoped read APIs."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.admin.catalog import list_active_categories, list_active_locations
from app.auth.dependencies import get_db
from app.auth.policy import IncidentPolicy, Principal, get_principal, require_permission
from app.auth.rate_limit import incident_create_limiter
from app.incidents.experience_models import InformationRequest
from app.incidents.models import Incident
from app.incidents.schemas import (
    LEGACY_CATEGORIES,
    CatalogEntry,
    CatalogId,
    DashboardSummaryResponse,
    IncidentPage,
    IncidentResponse,
    IncidentSummary,
    ManualTriageRequest,
    ReevaluateIncidentRequest,
    ReportCatalog,
    ReportCategoryEntry,
    ReportCreateRequest,
    ReporterIncidentCounts,
    RuleEvaluationResponse,
    validate_incident_create,
)
from app.incidents.service import (
    IdempotencyKeyConflict,
    create_incident,
    get_rule_evaluation_history,
    list_incidents,
    manual_triage,
    overdue_condition,
    reevaluate_incident,
    visible_incidents,
)
from app.models import Department, User
from app.workflow.contracts import WorkflowViolation


class IncidentRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()

        async def handle(request: Request):
            try:
                return await original(request)
            except WorkflowViolation as exc:
                return error_response(
                    exc.http_status,
                    exc.code,
                    exc.code.replace("_", " ").capitalize(),
                    _request_id(request),
                )
            except RequestValidationError as exc:
                details = [
                    {"field": ".".join(map(str, error["loc"])), "reason": error["type"]}
                    for error in exc.errors()
                ]
                return error_response(
                    422, "validation_error", "Invalid request", _request_id(request), details
                )
            except SQLAlchemyError:
                return error_response(
                    503, "service_unavailable", "Database unavailable", _request_id(request)
                )

        return handle


router = APIRouter(prefix="/api/v1/incidents", tags=["incidents"], route_class=IncidentRoute)
_create_schema = TypeAdapter(ReportCreateRequest).json_schema()
_create_definitions = _create_schema.pop("$defs")


def _inline_create_schema(node):
    # This schema is embedded in the operation, where root-level $defs would not resolve.
    if isinstance(node, dict):
        if "$ref" in node:
            return _inline_create_schema(_create_definitions[node["$ref"].split("/")[-1]])
        return {k: _inline_create_schema(v) for k, v in node.items() if k != "discriminator"}
    if isinstance(node, list):
        return [_inline_create_schema(item) for item in node]
    return node


def _request_id(request: Request) -> UUID:
    try:
        return UUID(request.headers.get("X-Request-ID", ""))
    except ValueError:
        return uuid4()


RequestId = Annotated[UUID, Depends(_request_id)]
DbSession = Annotated[Session, Depends(get_db)]
CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


def error_response(status_code: int, code: str, message: str, request_id: UUID, details=None):
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or [],
                "request_id": str(request_id),
            }
        },
        headers={"X-Request-ID": str(request_id)},
    )


def _enrich_incident_response(
    db: Session, incident: Incident, *, include_handler: bool
) -> IncidentResponse:
    dept_name: str | None = None
    if incident.department_id is not None:
        dept = db.get(Department, incident.department_id)
        if dept is not None:
            dept_name = dept.name
    handler_name: str | None = None
    if include_handler and incident.assigned_handler_id is not None:
        handler = db.get(User, incident.assigned_handler_id)
        if handler is not None:
            handler_name = handler.display_name
    result = IncidentResponse.model_validate(incident)
    updates: dict[str, object] = {"department_name": dept_name}
    if include_handler:
        updates["assigned_handler_name"] = handler_name
    else:
        updates["assigned_handler_id"] = None
        updates["assigned_handler_name"] = None
    return result.model_copy(update=updates)


def _enrich_incident_summaries(
    db: Session, incidents: list[Incident], now: datetime
) -> list[IncidentSummary]:
    dept_ids = {inc.department_id for inc in incidents if inc.department_id is not None}
    dept_names: dict[UUID, str] = {}
    if dept_ids:
        dept_names = {
            row.id: row.name
            for row in db.scalars(select(Department).where(Department.id.in_(dept_ids))).all()
        }
    return [
        IncidentSummary.model_validate(incident).model_copy(
            update={
                "department_name": (
                    dept_names.get(incident.department_id) if incident.department_id else None
                ),
                "overdue": bool(
                    incident.acknowledgment_deadline_at
                    and incident.acknowledged_at is None
                    and incident.acknowledgment_deadline_at < now
                ),
            }
        )
        for incident in incidents
    ]


@router.post(
    "",
    response_model=IncidentResponse,
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": _inline_create_schema(_create_schema)}},
        },
        "parameters": [
            {
                "name": "Idempotency-Key",
                "in": "header",
                "required": True,
                "schema": {"type": "string", "format": "uuid"},
            },
            {
                "name": "Draft-Version",
                "in": "header",
                "required": False,
                "schema": {"type": "integer", "minimum": 1, "maximum": 2147483647},
                "description": "Submit the current draft using its ID as Idempotency-Key",
            },
        ],
    },
)
async def post_incident(
    request: Request,
    response: Response,
    principal: Annotated[Principal, Depends(require_permission("report_incident"))],
    db: Annotated[Session, Depends(get_db)],
):
    request_id = _request_id(request)
    retry_after = incident_create_limiter.consume(principal.user_id)
    if retry_after is not None:
        resp = error_response(
            429, "rate_limited", "Quá nhiều yêu cầu gửi báo cáo. Hãy thử lại sau.", request_id
        )
        resp.headers["Retry-After"] = str(retry_after)
        return resp
    key_text = request.headers.get("Idempotency-Key")
    if not key_text:
        return error_response(
            400, "missing_idempotency_key", "Idempotency-Key is required", request_id
        )
    try:
        idempotency_key = UUID(key_text)
    except ValueError:
        return error_response(400, "bad_request", "Idempotency-Key must be a UUID", request_id)
    draft_version = None
    if "Draft-Version" in request.headers:
        try:
            draft_version = int(request.headers["Draft-Version"])
            if not 1 <= draft_version <= 2147483647:
                raise ValueError
        except ValueError:
            return error_response(422, "validation_error", "Invalid Draft-Version", request_id)
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/json":
        return error_response(415, "unsupported_media_type", "JSON body required", request_id)
    try:
        payload = validate_incident_create(await request.json())
    except ValidationError as exc:
        details = [
            {"field": ".".join(str(part) for part in error["loc"]), "reason": error["type"]}
            for error in exc.errors()
        ]
        return error_response(422, "validation_error", "Invalid incident data", request_id, details)
    except ValueError:
        return error_response(400, "bad_request", "Malformed JSON body", request_id)
    try:
        incident, created = await run_in_threadpool(
            create_incident,
            db,
            UUID(principal.user_id),
            idempotency_key,
            payload,
            request_id,
            draft_version,
        )
    except IdempotencyKeyConflict:
        return error_response(
            409, "idempotency_conflict", "Idempotency-Key was used with another body", request_id
        )
    response.status_code = 201 if created else 200
    response.headers["X-Request-ID"] = str(request_id)
    response.headers["Location"] = f"/api/v1/incidents/{incident.id}"
    staff_scope = IncidentPolicy().can_operate(principal, incident)
    return _enrich_incident_response(db, incident, include_handler=staff_scope)


@router.get("", response_model=IncidentPage)
def get_incidents(
    request: Request,
    response: Response,
    principal: Annotated[Principal, Depends(get_principal)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
    status: Literal["reported", "assigned", "in_progress", "resolved", "closed"] | None = None,
    category: Literal["water_leak", "electrical_hazard", "phishing"] | None = None,
    category_id: CatalogId | None = None,
    priority: Literal["p1", "p2", "p3"] | None = None,
    department_id: UUID | None = None,
    triage_required: bool | None = None,
    overdue: bool | None = None,
    handler_id: UUID | None = None,
    reported_from: date | None = None,
    reported_to: date | None = None,
    queue: Literal["awaiting_information", "unassigned"] | None = None,
    reporter_id: UUID | None = None,
    search: Annotated[str | None, Query(max_length=160)] = None,
):
    if category is not None and category_id is not None and category != category_id:
        return error_response(
            422, "validation_error", "category and category_id must match", _request_id(request)
        )
    now = datetime.now(UTC)
    if reported_to == date.max or (reported_from and reported_to and reported_from > reported_to):
        return error_response(
            422, "validation_error", "Invalid report date range", _request_id(request)
        )
    try:
        incidents, next_cursor = list_incidents(
            db,
            principal,
            limit=limit,
            cursor=cursor,
            status=status,
            category=category_id or category,
            priority=priority,
            department_id=department_id,
            triage_required=triage_required,
            overdue=overdue,
            now=now,
            handler_id=handler_id,
            reported_from=(
                datetime.combine(reported_from, time.min, UTC) if reported_from else None
            ),
            reported_before=(
                datetime.combine(reported_to + timedelta(days=1), time.min, UTC)
                if reported_to
                else None
            ),
            queue=queue,
            reporter_id=reporter_id,
            search=search,
        )
    except ValueError:
        return error_response(422, "validation_error", "Invalid cursor", _request_id(request))
    response.headers["X-Request-ID"] = str(_request_id(request))
    items = _enrich_incident_summaries(db, incidents, now)
    return IncidentPage(items=items, next_cursor=next_cursor)


@router.get("/dashboard/summary", response_model=DashboardSummaryResponse)
def staff_dashboard_summary(
    request: Request,
    response: Response,
    principal: Annotated[Principal, Depends(get_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> DashboardSummaryResponse:
    """Server-side aggregated KPIs and top urgent incidents for staff dashboards."""
    now = datetime.now(UTC)
    scope = visible_incidents(principal)
    active_cond = Incident.status.not_in(("resolved", "closed"))
    overdue_cond = overdue_condition(now)
    awaiting_exists = (
        select(InformationRequest.id)
        .where(
            InformationRequest.incident_id == Incident.id,
            InformationRequest.replied_at.is_(None),
        )
        .exists()
    )

    total, active, unacknowledged, awaiting_info, overdue_count, in_progress, done_count = (
        db.execute(
            select(
                func.count(Incident.id),
                func.count(Incident.id).filter(active_cond),
                func.count(Incident.id).filter(active_cond, Incident.acknowledged_at.is_(None)),
                func.count(Incident.id).filter(active_cond, awaiting_exists),
                func.count(Incident.id).filter(active_cond, overdue_cond),
                func.count(Incident.id).filter(Incident.status == "in_progress"),
                func.count(Incident.id).filter(Incident.status.in_(("resolved", "closed"))),
            ).where(scope)
        ).one()
    )

    urgent_rows = list(
        db.scalars(
            select(Incident)
            .where(
                scope,
                active_cond,
                (Incident.priority == "p1") | Incident.triage_required.is_(True) | overdue_cond,
            )
            .order_by(Incident.reported_at.desc(), Incident.id.desc())
            .limit(6)
        ).all()
    )

    response.headers["X-Request-ID"] = str(_request_id(request))
    return DashboardSummaryResponse(
        total=int(total or 0),
        active=int(active or 0),
        unacknowledged=int(unacknowledged or 0),
        awaiting_information=int(awaiting_info or 0),
        overdue=int(overdue_count or 0),
        in_progress=int(in_progress or 0),
        resolved_or_closed=int(done_count or 0),
        urgent_items=_enrich_incident_summaries(db, urgent_rows, now),
    )


@router.get("/catalog", response_model=ReportCatalog)
def get_report_catalog(principal: CurrentPrincipal, db: DbSession):
    return ReportCatalog(
        categories=[
            ReportCategoryEntry(
                id=item.code,
                label=item.name,
                accepts_general_reports=item.code not in LEGACY_CATEGORIES,
            )
            for item in list_active_categories(db)
        ],
        locations=[
            CatalogEntry(id=item.code, label=item.name) for item in list_active_locations(db)
        ],
    )


@router.get("/mine/counts", response_model=ReporterIncidentCounts)
def reporter_counts(
    principal: Annotated[Principal, Depends(get_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> ReporterIncidentCounts:
    total, active = db.execute(
        select(
            func.count(Incident.id),
            func.count(Incident.id).filter(Incident.status.not_in(("resolved", "closed"))),
        ).where(visible_incidents(principal), Incident.reporter_id == UUID(principal.user_id))
    ).one()
    return ReporterIncidentCounts(total=total, active=active)


@router.get("/{incident_id}", response_model=IncidentResponse)
def get_incident(
    incident_id: UUID,
    request: Request,
    response: Response,
    principal: Annotated[Principal, Depends(get_principal)],
    db: Annotated[Session, Depends(get_db)],
):
    incident = db.scalar(
        select(Incident).where(Incident.id == incident_id, visible_incidents(principal))
    )
    if incident is None:
        return error_response(404, "not_found", "Incident not found", _request_id(request))
    response.headers["X-Request-ID"] = str(_request_id(request))
    staff_scope = IncidentPolicy().can_operate(principal, incident)
    return _enrich_incident_response(db, incident, include_handler=staff_scope)


@router.get(
    "/{incident_id}/rule-evaluations",
    response_model=list[RuleEvaluationResponse],
)
def rule_evaluation_history(
    incident_id: UUID,
    db: DbSession,
    principal: CurrentPrincipal,
):
    return get_rule_evaluation_history(db, principal, incident_id)


@router.post(
    "/{incident_id}/triage",
    response_model=IncidentResponse,
)
def triage_incident(
    incident_id: UUID,
    payload: ManualTriageRequest,
    request_id: RequestId,
    db: DbSession,
    principal: CurrentPrincipal,
):
    try:
        incident = manual_triage(
            db,
            principal,
            incident_id,
            payload,
            request_id,
        )
        db.commit()
        return _enrich_incident_response(db, incident, include_handler=True)
    except Exception:
        db.rollback()
        raise


@router.post(
    "/{incident_id}/reevaluate",
    response_model=IncidentResponse,
)
def reevaluate_incident_route(
    incident_id: UUID,
    payload: ReevaluateIncidentRequest,
    request_id: RequestId,
    db: DbSession,
    principal: CurrentPrincipal,
):
    try:
        incident = reevaluate_incident(
            db,
            principal,
            incident_id,
            payload.expected_version,
            request_id,
        )
        db.commit()
        return _enrich_incident_response(db, incident, include_handler=True)
    except Exception:
        db.rollback()
        raise
