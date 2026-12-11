"""Active catalog lookup API (/api/v1/catalog/*) for forms, filters, and N2/N3/N6/N7."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.admin.catalog import (
    list_active_categories,
    list_active_departments,
    list_active_locations,
)
from app.admin.schemas import (
    CategorySummary,
    DepartmentSummary,
    LocationSummary,
    LocationType,
)
from app.auth.dependencies import get_current_user, get_db
from app.auth.errors import auth_request_id
from app.models import User

router = APIRouter(prefix="/api/v1/catalog", tags=["catalog"])

AuthenticatedUser = Annotated[User, Depends(get_current_user)]
Database = Annotated[Session, Depends(get_db)]


@router.get("/categories", response_model=list[CategorySummary])
def get_active_categories(
    user: AuthenticatedUser,
    db: Database,
    request: Request,
    response: Response,
):
    response.headers["X-Request-ID"] = auth_request_id(request)
    return [CategorySummary.model_validate(item) for item in list_active_categories(db)]


@router.get("/departments", response_model=list[DepartmentSummary])
def get_active_departments(
    user: AuthenticatedUser,
    db: Database,
    request: Request,
    response: Response,
):
    response.headers["X-Request-ID"] = auth_request_id(request)
    return [DepartmentSummary.model_validate(item) for item in list_active_departments(db)]


@router.get("/locations", response_model=list[LocationSummary])
def get_active_locations(
    user: AuthenticatedUser,
    db: Database,
    request: Request,
    response: Response,
    location_type: LocationType | None = None,
    parent_id: UUID | None = None,
):
    response.headers["X-Request-ID"] = auth_request_id(request)
    return [
        LocationSummary.model_validate(item)
        for item in list_active_locations(
            db,
            location_type=location_type,
            parent_id=parent_id,
        )
    ]
