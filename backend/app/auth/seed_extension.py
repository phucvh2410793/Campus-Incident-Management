"""Idempotent extension seed for N1-NC9/NC10: handlers, categories, and locations."""

import os
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin.models import IncidentCategory, Location
from app.auth.security import hash_password
from app.auth.seed_demo import DEMO_DEPARTMENTS
from app.db import SessionLocal
from app.models import Department, User


@dataclass(frozen=True)
class ExtensionHandler:
    id: UUID
    email: str
    display_name: str
    department_id: UUID


EXTENSION_HANDLERS = (
    ExtensionHandler(
        UUID("10000000-0000-4000-8000-000000000012"),
        "handler.safety@demo.invalid",
        "Safety & Electrical Handler",
        DEMO_DEPARTMENTS[1][0],
    ),
    ExtensionHandler(
        UUID("10000000-0000-4000-8000-000000000013"),
        "handler.it@demo.invalid",
        "IT Security Handler",
        DEMO_DEPARTMENTS[2][0],
    ),
    ExtensionHandler(
        UUID("10000000-0000-4000-8000-000000000014"),
        "handler.triage@demo.invalid",
        "Triage Queue Handler",
        DEMO_DEPARTMENTS[3][0],
    ),
)

DEFAULT_CATEGORIES = (
    (
        UUID("30000000-0000-4000-8000-000000000001"),
        "water_leak",
        "Rò nước / Ống nước",
        "Sự cố rò rỉ nước, tràn nước hoặc hư hỏng hệ thống cấp thoát nước.",
        DEMO_DEPARTMENTS[0][0],
        10,
    ),
    (
        UUID("30000000-0000-4000-8000-000000000002"),
        "electrical_hazard",
        "Nguy hiểm điện",
        "Dây điện hở, chập cháy, tia lửa điện hoặc mất an toàn nguồn điện.",
        DEMO_DEPARTMENTS[1][0],
        20,
    ),
    (
        UUID("30000000-0000-4000-8000-000000000003"),
        "phishing",
        "Lừa đảo / An toàn thông tin",
        "Email giả mạo, liên kết đáng ngờ hoặc nghi ngờ lộ tài khoản.",
        DEMO_DEPARTMENTS[2][0],
        30,
    ),
    (
        UUID("30000000-0000-4000-8000-000000000004"),
        "facility_damage",
        "Hư hỏng cơ sở vật chất",
        "Bàn ghế, cửa, khóa, điều hòa, đèn chiếu sáng hoặc thiết bị phòng học bị hỏng.",
        DEMO_DEPARTMENTS[0][0],
        40,
    ),
    (
        UUID("30000000-0000-4000-8000-000000000005"),
        "sanitation",
        "Vệ sinh môi trường",
        "Khu vực mất vệ sinh, rác thải, mùi hôi hoặc cần dọn dẹp khẩn.",
        DEMO_DEPARTMENTS[0][0],
        50,
    ),
    (
        UUID("30000000-0000-4000-8000-000000000006"),
        "lost_found",
        "Mất đồ / Nhặt được đồ",
        "Báo mất tài sản cá nhân hoặc bàn giao đồ nhặt được trong khuôn viên.",
        DEMO_DEPARTMENTS[3][0],
        60,
    ),
    (
        UUID("30000000-0000-4000-8000-000000000007"),
        "student_service",
        "Dịch vụ sinh viên",
        "Hỗ trợ thẻ sinh viên, phòng tự học, wifi hoặc tiện ích khuôn viên.",
        DEMO_DEPARTMENTS[2][0],
        70,
    ),
    (
        UUID("30000000-0000-4000-8000-000000000008"),
        "other_unknown",
        "Vấn đề khác / Chưa rõ",
        "Sự cố chưa xác định rõ nhóm; chuyển hàng đợi tiếp nhận chung để phân loại.",
        DEMO_DEPARTMENTS[3][0],
        80,
    ),
)

DEFAULT_LOCATIONS = (
    (UUID("40000000-0000-4000-8000-000000000001"), "A2", "Tòa nhà A2", "building", None),
    (UUID("40000000-0000-4000-8000-000000000002"), "A3", "Tòa nhà A3", "building", None),
    (UUID("40000000-0000-4000-8000-000000000003"), "B1", "Tòa nhà B1", "building", None),
    (
        UUID("40000000-0000-4000-8000-000000000011"),
        "A2-SANH",
        "Sảnh tầng 1 - A2",
        "area",
        UUID("40000000-0000-4000-8000-000000000001"),
    ),
    (
        UUID("40000000-0000-4000-8000-000000000012"),
        "SAN-CHINH",
        "Sân chính khuôn viên",
        "area",
        None,
    ),
    (
        UUID("40000000-0000-4000-8000-000000000021"),
        "A2-101",
        "Phòng A2-101",
        "room",
        UUID("40000000-0000-4000-8000-000000000001"),
    ),
    (
        UUID("40000000-0000-4000-8000-000000000022"),
        "A2-205",
        "Phòng A2-205",
        "room",
        UUID("40000000-0000-4000-8000-000000000001"),
    ),
    (
        UUID("40000000-0000-4000-8000-000000000023"),
        "A3-LAB1",
        "Phòng Lab A3-1",
        "room",
        UUID("40000000-0000-4000-8000-000000000002"),
    ),
)


def handler_password_from_env() -> str:
    password = os.environ.get("CIM_EXTENSION_HANDLER_PASSWORD") or os.environ.get(
        "CIM_DEMO_HANDLER_PASSWORD", ""
    )
    if len(password) < 12 or password == "replace-with-random-hex":
        raise ValueError(
            "Set CIM_EXTENSION_HANDLER_PASSWORD or CIM_DEMO_HANDLER_PASSWORD (min 12 chars)"
        )
    return password


def seed_catalog(session: Session) -> tuple[int, int]:
    """Idempotently seed default categories and campus locations."""
    created_categories = 0
    created_locations = 0

    for cat_id, code, name, description, dept_id, sort_order in DEFAULT_CATEGORIES:
        if session.get(IncidentCategory, cat_id) is None and (
            session.scalar(select(IncidentCategory.id).where(IncidentCategory.code == code))
            is None
        ):
            dept = session.get(Department, dept_id) if dept_id else None
            session.add(
                IncidentCategory(
                    id=cat_id,
                    code=code,
                    name=name,
                    description=description,
                    default_department_id=dept.id if dept else None,
                    is_active=True,
                    sort_order=sort_order,
                )
            )
            created_categories += 1
    session.flush()

    for loc_id, code, name, loc_type, parent_id in DEFAULT_LOCATIONS:
        if session.get(Location, loc_id) is None and (
            session.scalar(select(Location.id).where(Location.code == code)) is None
        ):
            session.add(
                Location(
                    id=loc_id,
                    code=code,
                    name=name,
                    location_type=loc_type,
                    parent_id=parent_id,
                    is_active=True,
                )
            )
            created_locations += 1
    session.flush()
    return created_categories, created_locations


def seed_department_handlers(session: Session, password: str) -> int:
    """Idempotently seed active handlers for every department so assignment testing works."""
    if len(password) < 12:
        raise ValueError("Handler password must be at least 12 characters")

    created_handlers = 0
    for account in EXTENSION_HANDLERS:
        if session.get(Department, account.department_id) is None:
            continue
        if session.get(User, account.id) is None and (
            session.scalar(select(User.id).where(User.email == account.email)) is None
        ):
            session.add(
                User(
                    id=account.id,
                    email=account.email,
                    display_name=account.display_name,
                    password_hash=hash_password(password),
                    role="handler",
                    department_id=account.department_id,
                    is_active=True,
                )
            )
            created_handlers += 1
    session.flush()
    return created_handlers


def seed_extension(session: Session, handler_password: str) -> dict[str, int]:
    categories, locations = seed_catalog(session)
    handlers = seed_department_handlers(session, handler_password)
    return {
        "categories": categories,
        "locations": locations,
        "handlers": handlers,
    }


def main() -> None:
    password = handler_password_from_env()
    with SessionLocal.begin() as session:
        counts = seed_extension(session, password)
    print(
        f"Extension seed complete: {counts['categories']} categories, "
        f"{counts['locations']} locations, {counts['handlers']} handlers created"
    )


if __name__ == "__main__":
    main()
