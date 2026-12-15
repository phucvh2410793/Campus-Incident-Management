"""Add configurable report categories and locations while retaining legacy reports."""

from uuid import UUID

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import insert

revision = "n2nc9_general_reports"
down_revision = "n1_nc9_catalog"
branch_labels = None
depends_on = None


CATEGORIES = (
    (
        "30000000-0000-4000-8000-000000000001",
        "water_leak",
        "Rò nước / Ống nước",
        "Sự cố rò rỉ nước, tràn nước hoặc hư hỏng hệ thống cấp thoát nước.",
        10,
    ),
    (
        "30000000-0000-4000-8000-000000000002",
        "electrical_hazard",
        "Nguy hiểm điện",
        "Dây điện hở, chập cháy, tia lửa điện hoặc mất an toàn nguồn điện.",
        20,
    ),
    (
        "30000000-0000-4000-8000-000000000003",
        "phishing",
        "Lừa đảo / An toàn thông tin",
        "Email giả mạo, liên kết đáng ngờ hoặc nghi ngờ lộ tài khoản.",
        30,
    ),
    (
        "30000000-0000-4000-8000-000000000004",
        "facility_damage",
        "Hư hỏng cơ sở vật chất",
        "Bàn ghế, cửa, khóa, điều hòa, đèn chiếu sáng hoặc thiết bị phòng học bị hỏng.",
        40,
    ),
    (
        "30000000-0000-4000-8000-000000000005",
        "sanitation",
        "Vệ sinh môi trường",
        "Khu vực mất vệ sinh, rác thải, mùi hôi hoặc cần dọn dẹp khẩn.",
        50,
    ),
    (
        "30000000-0000-4000-8000-000000000006",
        "lost_found",
        "Mất đồ / Nhặt được đồ",
        "Báo mất tài sản cá nhân hoặc bàn giao đồ nhặt được trong khuôn viên.",
        60,
    ),
    (
        "30000000-0000-4000-8000-000000000007",
        "student_service",
        "Dịch vụ sinh viên",
        "Hỗ trợ thẻ sinh viên, phòng tự học, wifi hoặc tiện ích khuôn viên.",
        70,
    ),
    (
        "30000000-0000-4000-8000-000000000008",
        "other_unknown",
        "Vấn đề khác / Chưa rõ",
        "Sự cố chưa xác định rõ nhóm; chuyển hàng đợi tiếp nhận chung để phân loại.",
        80,
    ),
)
LOCATIONS = (
    ("40000000-0000-4000-8000-000000000001", "A2", "Tòa nhà A2", "building", None),
    ("40000000-0000-4000-8000-000000000002", "A3", "Tòa nhà A3", "building", None),
    ("40000000-0000-4000-8000-000000000003", "B1", "Tòa nhà B1", "building", None),
    (
        "40000000-0000-4000-8000-000000000011",
        "A2-SANH",
        "Sảnh tầng 1 - A2",
        "area",
        "40000000-0000-4000-8000-000000000001",
    ),
    ("40000000-0000-4000-8000-000000000012", "SAN-CHINH", "Sân chính khuôn viên", "area", None),
    (
        "40000000-0000-4000-8000-000000000021",
        "A2-101",
        "Phòng A2-101",
        "room",
        "40000000-0000-4000-8000-000000000001",
    ),
    (
        "40000000-0000-4000-8000-000000000022",
        "A2-205",
        "Phòng A2-205",
        "room",
        "40000000-0000-4000-8000-000000000001",
    ),
    (
        "40000000-0000-4000-8000-000000000023",
        "A3-LAB1",
        "Phòng Lab A3-1",
        "room",
        "40000000-0000-4000-8000-000000000002",
    ),
)


def upgrade() -> None:
    categories = sa.table(
        "incident_categories",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("description", sa.String()),
        sa.column("sort_order", sa.Integer()),
    )
    for id_, code, name, description, order in CATEGORIES:
        op.execute(
            insert(categories)
            .values(id=UUID(id_), code=code, name=name, description=description, sort_order=order)
            .on_conflict_do_nothing(index_elements=["code"])
        )
    locations = sa.table(
        "locations",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("location_type", sa.String()),
        sa.column("parent_id", sa.Uuid()),
    )
    for id_, code, name, kind, parent in LOCATIONS:
        op.execute(
            insert(locations)
            .values(
                id=UUID(id_),
                code=code,
                name=name,
                location_type=kind,
                parent_id=UUID(parent) if parent else None,
            )
            .on_conflict_do_nothing(index_elements=["code"])
        )
    op.alter_column("incidents", "category", type_=sa.String(64))
    op.add_column("incidents", sa.Column("category_label", sa.String(120)))
    op.add_column("incidents", sa.Column("location_status", sa.String(20)))
    op.add_column("incidents", sa.Column("location_id", sa.String(64)))
    op.execute(
        "UPDATE incidents SET category_label = incident_categories.name "
        "FROM incident_categories WHERE incidents.category = incident_categories.code"
    )
    op.create_foreign_key(
        "fk_incidents_report_category", "incidents", "incident_categories", ["category"], ["code"]
    )
    op.create_foreign_key(
        "fk_incidents_report_location", "incidents", "locations", ["location_id"], ["code"]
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
    op.alter_column("incidents", "category", type_=sa.String(32))
