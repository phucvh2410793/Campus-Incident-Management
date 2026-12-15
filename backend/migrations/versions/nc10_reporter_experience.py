"""Add current drafts, information requests and reporter resolution feedback."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "nc10_reporter_experience"
down_revision = "n5_nc9_personal_inbox"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "incident_drafts",
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
    )
    op.create_table(
        "incident_information_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("incident_id", sa.Uuid(), sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reply_text", sa.Text()),
        sa.Column("replied_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_incident_information_requests_incident_id",
        "incident_information_requests",
        ["incident_id"],
    )
    op.add_column("incidents", sa.Column("resolution_confirmation", sa.JSON()))


def downgrade():
    op.drop_column("incidents", "resolution_confirmation")
    op.drop_table("incident_information_requests")
    op.drop_table("incident_drafts")
