"""Small administrator API for demo identities, departments and rule versions."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.admin.models import AdminAuditLog, IncidentCategory, Location
from app.admin.schemas import (
    AdminAuditLogSummary,
    CategoryCreate,
    CategoryPatch,
    CategorySummary,
    DepartmentCreate,
    DepartmentPatch,
    DepartmentSummary,
    LocationCreate,
    LocationPatch,
    LocationSummary,
    LocationType,
    Role,
    RuleVersionCreate,
    RuleVersionSummary,
    UserCreate,
    UserPage,
    UserPatch,
    UserSummary,
)
from app.auth.dependencies import get_db, lock_user, revoke_user_sessions
from app.auth.errors import auth_request_id
from app.auth.policy import require_roles
from app.auth.security import hash_password
from app.auth.seed_demo import DEMO_DEPARTMENTS
from app.models import Department, User
from app.rules.engine import MANUAL_QUEUE
from app.rules.models import RuleVersion


def admin_error(request: Request, status_code: int, code: str, details=None) -> JSONResponse:
    request_id = request.state.admin_request_id
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": code.replace("_", " ").capitalize(),
                "details": details or [],
                "request_id": request_id,
            }
        },
        headers={"X-Request-ID": request_id},
    )


class AdminRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()

        async def handle(request: Request):
            request.state.admin_request_id = auth_request_id(request)
            try:
                response = await original(request)
            except RequestValidationError as exc:
                details = [
                    {"field": ".".join(map(str, error["loc"])), "reason": error["type"]}
                    for error in exc.errors()
                ]
                return admin_error(request, 422, "validation_error", details)
            except HTTPException as exc:
                code = "forbidden" if exc.status_code == 403 else "not_found"
                return admin_error(request, exc.status_code, code)
            response.headers["X-Request-ID"] = request.state.admin_request_id
            return response

        return handle


MANUAL_QUEUE_ID = next(key for key, name in DEMO_DEPARTMENTS if name == MANUAL_QUEUE)

router = APIRouter(prefix="/api/v1/admin", tags=["administration"], route_class=AdminRoute)
Administrator = Annotated[User, Depends(require_roles("administrator"))]
Database = Annotated[Session, Depends(get_db)]


def user_snapshot(user: User) -> dict:
    """Never put a password hash or session token into audit data."""
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "department_id": str(user.department_id) if user.department_id else None,
        "is_active": user.is_active,
    }


def record_audit(
    db: Session,
    request: Request,
    actor: User,
    action: str,
    target_type: str,
    target_id: UUID,
    before: dict,
    after: dict,
) -> None:
    db.add(
        AdminAuditLog(
            actor_id=actor.id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            request_id=UUID(request.state.admin_request_id),
            before=before,
            after=after,
        )
    )


def commit_or_conflict(db: Session, request: Request):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return admin_error(request, 409, "conflict")
    return None


def department_problem(db: Session, role: str, department_id: UUID | None) -> bool:
    if role in {"handler", "department_manager"} and department_id is None:
        return True
    if department_id is None:
        return False
    department = db.get(Department, department_id)
    return department is None or not department.is_active


@router.get("/users", response_model=UserPage)
def list_users(
    actor: Administrator,
    db: Database,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: UUID | None = None,
    role: Role | None = None,
    department_id: UUID | None = None,
    is_active: bool | None = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
):
    statement = select(User)
    if cursor is not None:
        statement = statement.where(User.id > cursor)
    if role is not None:
        statement = statement.where(User.role == role)
    if department_id is not None:
        statement = statement.where(User.department_id == department_id)
    if is_active is not None:
        statement = statement.where(User.is_active == is_active)
    if q is not None and q.strip():
        pattern = f"%{q.strip().lower()}%"
        statement = statement.where(
            or_(func.lower(User.email).like(pattern), func.lower(User.display_name).like(pattern))
        )
    users = db.scalars(statement.order_by(User.id).limit(limit + 1)).all()
    return UserPage(
        items=[UserSummary.model_validate(user) for user in users[:limit]],
        next_cursor=users[limit - 1].id if len(users) > limit else None,
    )


@router.post("/users", response_model=UserSummary, status_code=201)
def create_user(payload: UserCreate, request: Request, actor: Administrator, db: Database):
    if department_problem(db, payload.role, payload.department_id):
        return admin_error(request, 422, "invalid_department")
    if db.scalar(select(User.id).where(func.lower(User.email) == payload.email.lower())):
        return admin_error(request, 409, "email_conflict")
    user = User(
        email=payload.email,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        department_id=payload.department_id,
        is_active=True,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return admin_error(request, 409, "email_conflict")
    record_audit(db, request, actor, "user.created", "user", user.id, {}, user_snapshot(user))
    error = commit_or_conflict(db, request)
    return error or UserSummary.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserSummary)
def update_user(
    user_id: UUID, payload: UserPatch, request: Request, actor: Administrator, db: Database
):
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        return admin_error(request, 404, "not_found")
    role = payload.role if "role" in payload.model_fields_set else user.role
    department_id = (
        payload.department_id if "department_id" in payload.model_fields_set else user.department_id
    )
    if department_problem(db, role, department_id):
        return admin_error(request, 422, "invalid_department")
    if user.id == actor.id and (
        ("is_active" in payload.model_fields_set and payload.is_active is False)
        or role != "administrator"
    ):
        return admin_error(request, 409, "cannot_demote_self")

    before = user_snapshot(user)
    role_or_department_changed = role != user.role or department_id != user.department_id
    password_changed = "password" in payload.model_fields_set and payload.password is not None
    if "display_name" in payload.model_fields_set and payload.display_name is not None:
        user.display_name = payload.display_name
    user.role = role
    user.department_id = department_id
    if password_changed:
        user.password_hash = hash_password(payload.password)  # type: ignore[arg-type]
    if "is_active" in payload.model_fields_set:
        if payload.is_active is False:
            lock_user(db, user)
        else:
            user.is_active = True
    if role_or_department_changed or password_changed:
        revoke_user_sessions(db, user.id)
    after = user_snapshot(user)
    if before != after or password_changed:
        record_audit(db, request, actor, "user.updated", "user", user.id, before, after)
    error = commit_or_conflict(db, request)
    return error or UserSummary.model_validate(user)


@router.get("/departments", response_model=list[DepartmentSummary])
def list_departments(actor: Administrator, db: Database):
    return [
        DepartmentSummary.model_validate(item)
        for item in db.scalars(select(Department).order_by(Department.name, Department.id)).all()
    ]


@router.post("/departments", response_model=DepartmentSummary, status_code=201)
def create_department(
    payload: DepartmentCreate, request: Request, actor: Administrator, db: Database
):
    if db.scalar(select(Department.id).where(func.lower(Department.name) == payload.name.lower())):
        return admin_error(request, 409, "department_conflict")
    department = Department(name=payload.name)
    db.add(department)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return admin_error(request, 409, "department_conflict")
    record_audit(
        db,
        request,
        actor,
        "department.created",
        "department",
        department.id,
        {},
        {"id": str(department.id), "name": department.name, "is_active": department.is_active},
    )
    error = commit_or_conflict(db, request)
    return error or DepartmentSummary.model_validate(department)


@router.patch("/departments/{department_id}", response_model=DepartmentSummary)
def update_department(
    department_id: UUID,
    payload: DepartmentPatch,
    request: Request,
    actor: Administrator,
    db: Database,
):
    department = db.scalar(
        select(Department).where(Department.id == department_id).with_for_update()
    )
    if department is None:
        return admin_error(request, 404, "not_found")

    before = {
        "id": str(department.id),
        "name": department.name,
        "is_active": department.is_active,
    }
    if "name" in payload.model_fields_set and payload.name is not None:
        conflict = db.scalar(
            select(Department.id).where(
                func.lower(Department.name) == payload.name.lower(),
                Department.id != department_id,
            )
        )
        if conflict is not None:
            return admin_error(request, 409, "department_conflict")
        department.name = payload.name
    if "is_active" in payload.model_fields_set and payload.is_active is not None:
        if not payload.is_active and (
            department.id == MANUAL_QUEUE_ID or before["name"] == MANUAL_QUEUE
        ):
            return admin_error(request, 409, "department_required_for_triage")
        department.is_active = payload.is_active

    after = {
        "id": str(department.id),
        "name": department.name,
        "is_active": department.is_active,
    }
    if before != after:
        record_audit(
            db, request, actor, "department.updated", "department", department.id, before, after
        )
    error = commit_or_conflict(db, request)
    return error or DepartmentSummary.model_validate(department)


def category_snapshot(category: IncidentCategory) -> dict:
    return {
        "id": str(category.id),
        "code": category.code,
        "name": category.name,
        "description": category.description,
        "default_department_id": (
            str(category.default_department_id) if category.default_department_id else None
        ),
        "is_active": category.is_active,
        "sort_order": category.sort_order,
    }


@router.get("/categories", response_model=list[CategorySummary])
def list_categories(
    actor: Administrator,
    db: Database,
    is_active: bool | None = None,
):
    stmt = select(IncidentCategory)
    if is_active is not None:
        stmt = stmt.where(IncidentCategory.is_active == is_active)
    items = db.scalars(
        stmt.order_by(IncidentCategory.sort_order, IncidentCategory.name, IncidentCategory.id)
    ).all()
    return [CategorySummary.model_validate(item) for item in items]


@router.post("/categories", response_model=CategorySummary, status_code=201)
def create_category(payload: CategoryCreate, request: Request, actor: Administrator, db: Database):
    if payload.default_department_id is not None:
        default_dept = db.get(Department, payload.default_department_id)
        if default_dept is None or not default_dept.is_active:
            return admin_error(request, 422, "invalid_department")

    conflict = db.scalar(
        select(IncidentCategory.id).where(
            or_(
                func.lower(IncidentCategory.code) == payload.code.lower(),
                func.lower(IncidentCategory.name) == payload.name.lower(),
            )
        )
    )
    if conflict is not None:
        return admin_error(request, 409, "category_conflict")

    category = IncidentCategory(
        code=payload.code,
        name=payload.name,
        description=payload.description,
        default_department_id=payload.default_department_id,
        is_active=True,
        sort_order=payload.sort_order,
    )
    db.add(category)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return admin_error(request, 409, "category_conflict")

    record_audit(
        db,
        request,
        actor,
        "category.created",
        "category",
        category.id,
        {},
        category_snapshot(category),
    )
    error = commit_or_conflict(db, request)
    return error or CategorySummary.model_validate(category)


@router.patch("/categories/{category_id}", response_model=CategorySummary)
def update_category(
    category_id: UUID,
    payload: CategoryPatch,
    request: Request,
    actor: Administrator,
    db: Database,
):
    category = db.scalar(
        select(IncidentCategory).where(IncidentCategory.id == category_id).with_for_update()
    )
    if category is None:
        return admin_error(request, 404, "not_found")

    if (
        "default_department_id" in payload.model_fields_set
        and payload.default_department_id is not None
    ):
        default_dept = db.get(Department, payload.default_department_id)
        if default_dept is None or not default_dept.is_active:
            return admin_error(request, 422, "invalid_department")

    before = category_snapshot(category)
    if "name" in payload.model_fields_set and payload.name is not None:
        conflict = db.scalar(
            select(IncidentCategory.id).where(
                func.lower(IncidentCategory.name) == payload.name.lower(),
                IncidentCategory.id != category_id,
            )
        )
        if conflict is not None:
            return admin_error(request, 409, "category_conflict")
        category.name = payload.name
    if "description" in payload.model_fields_set:
        category.description = payload.description
    if "default_department_id" in payload.model_fields_set:
        category.default_department_id = payload.default_department_id
    if "is_active" in payload.model_fields_set and payload.is_active is not None:
        category.is_active = payload.is_active
    if "sort_order" in payload.model_fields_set and payload.sort_order is not None:
        category.sort_order = payload.sort_order

    after = category_snapshot(category)
    if before != after:
        record_audit(db, request, actor, "category.updated", "category", category.id, before, after)
    error = commit_or_conflict(db, request)
    return error or CategorySummary.model_validate(category)


def location_snapshot(location: Location) -> dict:
    return {
        "id": str(location.id),
        "code": location.code,
        "name": location.name,
        "location_type": location.location_type,
        "parent_id": str(location.parent_id) if location.parent_id else None,
        "is_active": location.is_active,
    }


def invalid_location_parent(
    db: Session, location_type: str, parent_id: UUID | None, self_id: UUID | None = None
) -> bool:
    if parent_id is None:
        return False
    if self_id is not None and parent_id == self_id:
        return True
    if location_type == "building":
        return True
    parent = db.get(Location, parent_id)
    if parent is None:
        return True
    if location_type == "area":
        return parent.location_type != "building"
    if location_type == "room":
        return parent.location_type not in {"building", "area"}
    return True


@router.get("/locations", response_model=list[LocationSummary])
def list_locations(
    actor: Administrator,
    db: Database,
    location_type: LocationType | None = None,
    parent_id: UUID | None = None,
    is_active: bool | None = None,
):
    stmt = select(Location)
    if location_type is not None:
        stmt = stmt.where(Location.location_type == location_type)
    if parent_id is not None:
        stmt = stmt.where(Location.parent_id == parent_id)
    if is_active is not None:
        stmt = stmt.where(Location.is_active == is_active)
    items = db.scalars(stmt.order_by(Location.location_type, Location.name, Location.id)).all()
    return [LocationSummary.model_validate(item) for item in items]


@router.post("/locations", response_model=LocationSummary, status_code=201)
def create_location(payload: LocationCreate, request: Request, actor: Administrator, db: Database):
    if invalid_location_parent(db, payload.location_type, payload.parent_id):
        return admin_error(request, 422, "invalid_parent_location")

    if db.scalar(select(Location.id).where(func.lower(Location.code) == payload.code.lower())):
        return admin_error(request, 409, "location_conflict")

    location = Location(
        code=payload.code,
        name=payload.name,
        location_type=payload.location_type,
        parent_id=payload.parent_id,
        is_active=True,
    )
    db.add(location)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return admin_error(request, 409, "location_conflict")

    record_audit(
        db,
        request,
        actor,
        "location.created",
        "location",
        location.id,
        {},
        location_snapshot(location),
    )
    error = commit_or_conflict(db, request)
    return error or LocationSummary.model_validate(location)


@router.patch("/locations/{location_id}", response_model=LocationSummary)
def update_location(
    location_id: UUID,
    payload: LocationPatch,
    request: Request,
    actor: Administrator,
    db: Database,
):
    location = db.scalar(select(Location).where(Location.id == location_id).with_for_update())
    if location is None:
        return admin_error(request, 404, "not_found")

    new_parent_id = (
        payload.parent_id if "parent_id" in payload.model_fields_set else location.parent_id
    )
    if invalid_location_parent(db, location.location_type, new_parent_id, self_id=location_id):
        return admin_error(request, 422, "invalid_parent_location")

    before = location_snapshot(location)
    if "name" in payload.model_fields_set and payload.name is not None:
        location.name = payload.name
    if "parent_id" in payload.model_fields_set:
        location.parent_id = payload.parent_id
    if "is_active" in payload.model_fields_set and payload.is_active is not None:
        location.is_active = payload.is_active

    after = location_snapshot(location)
    if before != after:
        record_audit(db, request, actor, "location.updated", "location", location.id, before, after)
    error = commit_or_conflict(db, request)
    return error or LocationSummary.model_validate(location)


@router.get("/audit-logs", response_model=list[AdminAuditLogSummary])
def list_audit_logs(
    actor: Administrator,
    db: Database,
    target_type: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    stmt = select(AdminAuditLog)
    if target_type is not None:
        stmt = stmt.where(AdminAuditLog.target_type == target_type)
    items = db.scalars(
        stmt.order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc()).limit(limit)
    ).all()
    return [AdminAuditLogSummary.model_validate(item) for item in items]


@router.get("/rules", response_model=list[RuleVersionSummary])
def list_rules(actor: Administrator, db: Database):
    return [
        RuleVersionSummary.model_validate(item)
        for item in db.scalars(
            select(RuleVersion).order_by(RuleVersion.created_at.desc(), RuleVersion.id.desc())
        ).all()
    ]


@router.post("/rules/versions", response_model=RuleVersionSummary, status_code=201)
def create_rule_version(
    payload: RuleVersionCreate, request: Request, actor: Administrator, db: Database
):
    if db.scalar(select(RuleVersion.id).where(RuleVersion.version == payload.version)):
        return admin_error(request, 409, "version_conflict")
    departments = {
        department.name.casefold(): department.id
        for department in db.scalars(select(Department).where(Department.is_active.is_(True)))
    }
    if any(rule.department.casefold() not in departments for rule in payload.rules):
        return admin_error(request, 422, "invalid_department")
    # Stored definitions are evaluated dynamically once activated.
    version = RuleVersion(
        version=payload.version,
        rules=[
            {
                **rule.model_dump(mode="json", exclude_defaults=True),
                "department_id": str(departments[rule.department.casefold()]),
            }
            for rule in payload.rules
        ],
        is_active=False,
    )
    db.add(version)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return admin_error(request, 409, "version_conflict")
    record_audit(
        db,
        request,
        actor,
        "rule_version.created",
        "rule_version",
        version.id,
        {},
        {
            "id": str(version.id),
            "version": version.version,
            "rule_count": len(version.rules),
            "is_active": False,
        },
    )
    error = commit_or_conflict(db, request)
    return error or RuleVersionSummary.model_validate(version)


@router.post(
    "/rules/versions/{version_id}/activate",
    response_model=RuleVersionSummary,
)
def activate_rule_version(
    version_id: UUID,
    request: Request,
    actor: Administrator,
    db: Database,
):
    # Lock rule versions to prevent concurrent activation changes.
    versions = db.scalars(select(RuleVersion).order_by(RuleVersion.id).with_for_update()).all()

    target = next(
        (item for item in versions if item.id == version_id),
        None,
    )

    if target is None:
        return admin_error(request, 404, "rule_version_not_found")

    before = {"active_versions": [str(item.id) for item in versions if item.is_active]}

    # Only one rule version should be active.
    for item in versions:
        item.is_active = item.id == version_id

    record_audit(
        db,
        request,
        actor,
        "rule_version.activated",
        "rule_version",
        target.id,
        before,
        {
            "id": str(target.id),
            "version": target.version,
            "is_active": True,
        },
    )

    error = commit_or_conflict(db, request)
    return error or RuleVersionSummary.model_validate(target)
