"""Audit records for administrative changes outside an incident."""

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"
    __table_args__ = (
        sa.Index("ix_admin_audit_actor_created", "actor_id", "created_at"),
        sa.Index("ix_admin_audit_target", "target_type", "target_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"), nullable=False)
    action: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    target_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    request_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    before: Mapped[dict] = mapped_column(sa.JSON, nullable=False)
    after: Mapped[dict] = mapped_column(sa.JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


class IncidentCategory(Base):
    """Dynamic incident category catalog owned by N1."""

    __tablename__ = "incident_categories"
    __table_args__ = (
        sa.Index("ix_incident_categories_active_sort", "is_active", "sort_order", "name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(sa.String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(sa.String(120), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    default_department_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("departments.id"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(sa.Boolean, server_default=sa.true(), nullable=False)
    sort_order: Mapped[int] = mapped_column(sa.Integer, server_default="0", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
        nullable=False,
    )


class Location(Base):
    """Campus location hierarchy (building -> area -> room) owned by N1."""

    __tablename__ = "locations"
    __table_args__ = (
        sa.CheckConstraint(
            "location_type IN ('building', 'area', 'room')",
            name="ck_locations_type",
        ),
        sa.Index("ix_locations_type_active", "location_type", "is_active"),
        sa.Index("ix_locations_parent_id", "parent_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(sa.String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    location_type: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("locations.id"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(sa.Boolean, server_default=sa.true(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
        nullable=False,
    )
