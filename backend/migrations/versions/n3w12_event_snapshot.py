"""Persist event evaluation snapshots without changing the webhook envelope."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "n3w12_event_snapshot"
down_revision = "n1_n2_w6_merge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "outbox_events", sa.Column("evaluation_result", postgresql.JSONB(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("outbox_events", "evaluation_result")
