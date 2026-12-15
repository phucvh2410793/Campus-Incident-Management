"""Add personal web inbox notifications table (N5-NC9).

Revision ID: n5_nc9_personal_inbox
Revises: n2nc9_general_reports
Create Date: 2026-12-07
"""

import sqlalchemy as sa
from alembic import op

revision = "n5_nc9_personal_inbox"
down_revision = "n2nc9_general_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "inbox_notifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column(
            "recipient_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("recipient_role", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column("deep_link", sa.String(length=255), nullable=False),
        sa.Column("is_read", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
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
            "(NOT is_read AND read_at IS NULL) OR (is_read AND read_at IS NOT NULL)",
            name="ck_inbox_notifications_read_consistency",
        ),
        sa.UniqueConstraint(
            "event_id",
            "recipient_user_id",
            name="uq_inbox_notifications_event_recipient",
        ),
    )
    op.create_index(
        "ix_inbox_notifications_user_cursor",
        "inbox_notifications",
        ["recipient_user_id", "created_at", "id"],
    )
    op.create_index(
        "ix_inbox_notifications_user_unread",
        "inbox_notifications",
        ["recipient_user_id", "is_read", "created_at", "id"],
    )
    op.create_index(
        "ix_inbox_notifications_incident_id",
        "inbox_notifications",
        ["incident_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_inbox_notifications_incident_id", table_name="inbox_notifications")
    op.drop_index("ix_inbox_notifications_user_unread", table_name="inbox_notifications")
    op.drop_index("ix_inbox_notifications_user_cursor", table_name="inbox_notifications")
    op.drop_table("inbox_notifications")
