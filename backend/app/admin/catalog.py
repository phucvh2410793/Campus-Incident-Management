"""Catalog lookup helpers shared with incident (N2) and routing (N3) services."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin.models import IncidentCategory, Location
from app.models import Department


def list_active_categories(db: Session) -> list[IncidentCategory]:
    return list(
        db.scalars(
            select(IncidentCategory)
            .where(IncidentCategory.is_active.is_(True))
            .order_by(IncidentCategory.sort_order, IncidentCategory.name, IncidentCategory.id)
        ).all()
    )


def get_category_by_id(db: Session, category_id: UUID) -> IncidentCategory | None:
    return db.get(IncidentCategory, category_id)


def get_active_category_by_id(db: Session, category_id: UUID) -> IncidentCategory | None:
    return db.scalar(
        select(IncidentCategory).where(
            IncidentCategory.id == category_id,
            IncidentCategory.is_active.is_(True),
        )
    )


def get_active_category_by_code(db: Session, code: str) -> IncidentCategory | None:
    return db.scalar(
        select(IncidentCategory).where(
            IncidentCategory.code == code,
            IncidentCategory.is_active.is_(True),
        )
    )


def list_active_departments(db: Session) -> list[Department]:
    return list(
        db.scalars(
            select(Department)
            .where(Department.is_active.is_(True))
            .order_by(Department.name, Department.id)
        ).all()
    )


def list_active_locations(
    db: Session,
    *,
    location_type: str | None = None,
    parent_id: UUID | None = None,
) -> list[Location]:
    stmt = select(Location).where(Location.is_active.is_(True))
    if location_type is not None:
        stmt = stmt.where(Location.location_type == location_type)
    if parent_id is not None:
        stmt = stmt.where(Location.parent_id == parent_id)
    return list(
        db.scalars(stmt.order_by(Location.location_type, Location.name, Location.id)).all()
    )


def get_active_location_by_id(db: Session, location_id: UUID) -> Location | None:
    return db.scalar(
        select(Location).where(
            Location.id == location_id,
            Location.is_active.is_(True),
        )
    )
