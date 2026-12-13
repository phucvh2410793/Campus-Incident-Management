"""Add configurable report categories and locations while retaining legacy reports."""

import sqlalchemy as sa
from alembic import op

revision = "n2nc9_general_reports"
down_revision = "n3w12_event_snapshot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    categories = op.create_table(
        "report_categories",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "accepts_general_reports", sa.Boolean(), server_default=sa.true(), nullable=False
        ),
    )
    op.bulk_insert(
        categories,
        [
            {"id": code, "label": label, "accepts_general_reports": general}
            for code, label, general in (
                ("water_leak", "Rò nước", False),
                ("electrical_hazard", "Nguy cơ về điện", False),
                ("phishing", "Lừa đảo trực tuyến", False),
                ("lost_property", "Mất đồ", True),
                ("sanitation", "Vệ sinh", True),
                ("student_services", "Dịch vụ sinh viên", True),
                ("other", "Khác/chưa rõ", True),
            )
        ],
    )
    locations = op.create_table(
        "report_locations",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.bulk_insert(locations, [{"id": "a3", "label": "A3"}])
    op.add_column("incidents", sa.Column("category_label", sa.String(120)))
    op.add_column("incidents", sa.Column("location_status", sa.String(20)))
    op.add_column("incidents", sa.Column("location_id", sa.String(32)))
    op.execute(
        "UPDATE incidents SET category_label = report_categories.label "
        "FROM report_categories WHERE incidents.category = report_categories.id"
    )
    op.create_foreign_key(
        "fk_incidents_report_category", "incidents", "report_categories", ["category"], ["id"]
    )
    op.create_foreign_key(
        "fk_incidents_report_location", "incidents", "report_locations", ["location_id"], ["id"]
    )
    op.create_check_constraint(
        "ck_incidents_location",
        "incidents",
        "CASE WHEN location_status IS NULL THEN location_id IS NULL "
        "WHEN location_status = 'known' THEN location_id IS NOT NULL "
        "WHEN location_status IN ('unknown', 'not_applicable') THEN location_id IS NULL "
        "ELSE FALSE END",
    )
    op.drop_constraint("ck_incidents_category", "incidents", type_="check")


def downgrade() -> None:
    op.create_check_constraint(
        "ck_incidents_category",
        "incidents",
        "category IN ('water_leak', 'electrical_hazard', 'phishing')",
    )
    op.drop_constraint("ck_incidents_location", "incidents", type_="check")
    op.drop_constraint("fk_incidents_report_location", "incidents", type_="foreignkey")
    op.drop_constraint("fk_incidents_report_category", "incidents", type_="foreignkey")
    for column in ("location_id", "location_status", "category_label"):
        op.drop_column("incidents", column)
    op.drop_table("report_locations")
    op.drop_table("report_categories")
