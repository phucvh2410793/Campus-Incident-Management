"""N1-NC9 tests: HttpOnly session restore/refresh/logout and catalog/location management."""

from uuid import uuid4

from app.admin.catalog import (
    get_active_category_by_code,
    get_active_category_by_id,
    get_active_location_by_id,
)
from app.auth.security import hash_password
from app.models import Department, User


def create_user(
    db_session, *, role: str, department_id=None, password: str = "Valid-password-123!"
):
    user = User(
        id=uuid4(),
        email=f"nc9-{role}-{uuid4().hex[:8]}@example.com",
        display_name=f"NC9 {role}",
        password_hash=hash_password(password),
        role=role,
        department_id=department_id,
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()
    return user


def login_headers(client, email: str, password: str = "Valid-password-123!") -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_session_refresh_cookie_rotates_and_logout_revokes(client, db_session):
    user = create_user(db_session, role="reporter")
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "Valid-password-123!"},
    )
    assert login_resp.status_code == 200
    assert "cim_session" in client.cookies
    first_token = login_resp.json()["access_token"]

    # Refresh using the HttpOnly cookie (no Authorization header)
    refresh_resp = client.post("/api/v1/auth/refresh")
    assert refresh_resp.status_code == 200, refresh_resp.text
    rotated_token = refresh_resp.json()["access_token"]
    assert rotated_token != first_token
    assert refresh_resp.json()["user"]["email"] == user.email

    # Old bearer token was rotated and must be rejected
    me_old = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {first_token}"})
    assert me_old.status_code == 401

    # New rotated token works, and logout revokes both cookie and session
    me_new = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {rotated_token}"})
    assert me_new.status_code == 200
    logout_resp = client.post("/api/v1/auth/logout")
    assert logout_resp.status_code == 204
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_locked_user_cannot_refresh_session(client, db_session):
    dept = Department(id=uuid4(), name=f"Dept-{uuid4().hex[:6]}")
    db_session.add(dept)
    db_session.flush()

    admin = create_user(db_session, role="administrator")
    reporter = create_user(db_session, role="reporter")

    # Reporter logs in (capture reporter's HttpOnly cookie before admin logs in)
    reporter_login = client.post(
        "/api/v1/auth/login",
        json={"email": reporter.email, "password": "Valid-password-123!"},
    )
    assert reporter_login.status_code == 200
    reporter_cookie = reporter_login.cookies.get("cim_session")
    assert reporter_cookie

    # Admin locks reporter
    admin_headers = login_headers(client, admin.email)
    patch_resp = client.patch(
        f"/api/v1/admin/users/{reporter.id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert patch_resp.status_code == 200, patch_resp.text

    # Reporter refresh with reporter's cookie must now fail with 401
    client.cookies.clear()
    assert (
        client.post("/api/v1/auth/refresh", cookies={"cim_session": reporter_cookie}).status_code
        == 401
    )


def test_admin_catalog_department_location_crud_disable_and_audit(client, db_session):
    dept = Department(id=uuid4(), name=f"Dept-NC9-{uuid4().hex[:6]}")
    db_session.add(dept)
    db_session.flush()

    admin = create_user(db_session, role="administrator")
    reporter = create_user(db_session, role="reporter")

    admin_headers = login_headers(client, admin.email)
    reporter_headers = login_headers(client, reporter.email)

    # Non-admin cannot access admin catalog endpoints
    assert (
        client.post(
            "/api/v1/admin/categories",
            headers=reporter_headers,
            json={"code": "broken_chair", "name": "Ghế hỏng"},
        ).status_code
        == 403
    )

    # Admin creates a category
    cat_resp = client.post(
        "/api/v1/admin/categories",
        headers=admin_headers,
        json={
            "code": "broken_chair",
            "name": "Ghế hỏng",
            "description": "Hư hỏng bàn ghế phòng học",
            "default_department_id": str(dept.id),
            "sort_order": 15,
        },
    )
    assert cat_resp.status_code == 201, cat_resp.text
    cat_id = cat_resp.json()["id"]

    # Duplicate code or name returns 409
    assert (
        client.post(
            "/api/v1/admin/categories",
            headers=admin_headers,
            json={"code": "broken_chair", "name": "Tên khác"},
        ).status_code
        == 409
    )

    # Active lookup returns the category for any authenticated user
    lookup_cats = client.get("/api/v1/catalog/categories", headers=reporter_headers)
    assert lookup_cats.status_code == 200
    assert any(c["id"] == cat_id for c in lookup_cats.json())
    assert get_active_category_by_code(db_session, "broken_chair") is not None

    # Disable category -> excluded from active lookup, still in admin list
    disable_resp = client.patch(
        f"/api/v1/admin/categories/{cat_id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert disable_resp.status_code == 200
    assert disable_resp.json()["is_active"] is False
    assert get_active_category_by_id(db_session, cat_id) is None

    lookup_after = client.get("/api/v1/catalog/categories", headers=reporter_headers)
    assert all(c["id"] != cat_id for c in lookup_after.json())

    # Location hierarchy: building -> room, reject building with parent
    bldg_resp = client.post(
        "/api/v1/admin/locations",
        headers=admin_headers,
        json={"code": f"B-{uuid4().hex[:4]}", "name": "Tòa A2", "location_type": "building"},
    )
    assert bldg_resp.status_code == 201, bldg_resp.text
    bldg_id = bldg_resp.json()["id"]

    bad_bldg = client.post(
        "/api/v1/admin/locations",
        headers=admin_headers,
        json={
            "code": f"B2-{uuid4().hex[:4]}",
            "name": "Tòa con",
            "location_type": "building",
            "parent_id": bldg_id,
        },
    )
    assert bad_bldg.status_code == 422

    room_resp = client.post(
        "/api/v1/admin/locations",
        headers=admin_headers,
        json={
            "code": f"R-{uuid4().hex[:4]}",
            "name": "Phòng 101",
            "location_type": "room",
            "parent_id": bldg_id,
        },
    )
    assert room_resp.status_code == 201, room_resp.text
    room_id = room_resp.json()["id"]
    assert get_active_location_by_id(db_session, room_id) is not None

    # Disable department & verify excluded from active catalog
    dept_patch = client.patch(
        f"/api/v1/admin/departments/{dept.id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert dept_patch.status_code == 200
    assert dept_patch.json()["is_active"] is False
    active_depts = client.get("/api/v1/catalog/departments", headers=reporter_headers)
    assert all(d["id"] != str(dept.id) for d in active_depts.json())

    # Audit logs recorded
    audits = client.get("/api/v1/admin/audit-logs?limit=20", headers=admin_headers)
    assert audits.status_code == 200
    actions = {item["action"] for item in audits.json()}
    expected_actions = {
        "category.created",
        "category.updated",
        "location.created",
        "department.updated",
    }
    assert expected_actions <= actions
