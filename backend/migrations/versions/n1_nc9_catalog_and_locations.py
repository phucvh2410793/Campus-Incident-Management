"""Add incident_categories, locations, and department is_active for N1-NC9.

Revision ID: n1_nc9_catalog
Revises: n3w12_event_snapshot
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "n1_nc9_catalog"
down_revision = "n3w12_event_snapshot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "departments",
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
    )

    op.create_table(
        "incident_categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("default_department_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["default_department_id"], ["departments.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.UniqueConstraint("name"),
    )
    op.create_index(
        "ix_incident_categories_active_sort",
        "incident_categories",
        ["is_active", "sort_order", "name"],
    )

    op.create_table(
        "locations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("location_type", sa.String(length=24), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "location_type IN ('building', 'area', 'room')",
            name="ck_locations_type",
        ),
        sa.ForeignKeyConstraint(["parent_id"], ["locations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index("ix_locations_type_active", "locations", ["location_type", "is_active"])
    op.create_index("ix_locations_parent_id", "locations", ["parent_id"])


def downgrade() -> None:
    op.drop_index("ix_locations_parent_id", table_name="locations")
    op.drop_index("ix_locations_type_active", table_name="locations")
    op.drop_table("locations")

    op.drop_index("ix_incident_categories_active_sort", table_name="incident_categories")
    op.drop_table("incident_categories")

    op.drop_column("departments", "is_active")
