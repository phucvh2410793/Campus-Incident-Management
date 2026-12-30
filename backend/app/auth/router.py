from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DBSession

from app.auth.dependencies import (
    AuthenticatedSession,
    get_authenticated_session,
    get_current_user,
    get_db,
    get_refresh_session,
)
from app.auth.errors import auth_request_id
from app.auth.models import Session as UserSession
from app.auth.rate_limit import login_limiter, refresh_limiter
from app.auth.schemas import (
    ChangePasswordRequest,
    ErrorResponse,
    LoginRequest,
    LoginResponse,
    SessionSummary,
    UserResponse,
)
from app.auth.security import (
    DUMMY_PASSWORD_HASH,
    create_session_token,
    hash_password,
    hash_session_token,
    verify_password,
)
from app.core.config import get_settings
from app.models import User

router = APIRouter(
    prefix="/api/v1/auth",
    tags=["authentication"],
)

SESSION_DURATION_HOURS = 8
SESSION_COOKIE_PATH = "/api/v1/auth"


def set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=SESSION_DURATION_HOURS * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
        path=SESSION_COOKIE_PATH,
    )


def clear_session_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.session_cookie_name,
        path=SESSION_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
    )


def user_response(user: User) -> UserResponse:
    return UserResponse(
        id=str(user.id),
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        department_id=str(user.department_id) if user.department_id else None,
        is_active=user.is_active,
    )


def login_error(
    code: str,
    message: str,
    request_id: str,
    status_code: int,
    extra_headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": [],
                "request_id": request_id,
            }
        },
        headers={"X-Request-ID": request_id, **(extra_headers or {})},
    )


@router.post(
    "/login",
    response_model=LoginResponse,
    responses={
        200: {"model": LoginResponse, "description": "Đăng nhập thành công, trả về Bearer Token"},
        401: {"model": ErrorResponse, "description": "Email hoặc mật khẩu không chính xác"},
        429: {"model": ErrorResponse, "description": "Quá nhiều lần thử sai, bị giới hạn tần suất"},
    },
)
def login(
    payload: LoginRequest,
    db: Annotated[DBSession, Depends(get_db)],
    request: Request,
    response: Response,
) -> LoginResponse | JSONResponse:
    request_id = auth_request_id(request)
    response.headers["X-Request-ID"] = request_id
    email = str(payload.email).lower()
    ip_address = request.client.host if request.client else "unknown"

    retry_after = login_limiter.retry_after(email, ip_address)
    if retry_after is not None:
        return login_error(
            "rate_limited",
            "Quá nhiều lần đăng nhập sai. Hãy thử lại sau.",
            request_id,
            status.HTTP_429_TOO_MANY_REQUESTS,
            {"Retry-After": str(retry_after)},
        )

    user = db.scalar(select(User).where(User.email == email))

    # Always run Argon2 verification to mitigate email-enumeration timing oracles.
    candidate_hash = (
        user.password_hash if (user is not None and user.is_active) else DUMMY_PASSWORD_HASH
    )
    password_ok = verify_password(payload.password, candidate_hash)

    if user is None or not user.is_active or not password_ok:
        login_limiter.record_failure(email, ip_address)
        return login_error(
            "invalid_credentials",
            "Email hoặc mật khẩu không đúng.",
            request_id,
            status.HTTP_401_UNAUTHORIZED,
            {"WWW-Authenticate": "Bearer"},
        )

    login_limiter.clear(email, ip_address)
    token = create_session_token()
    expires_at = datetime.now(UTC) + timedelta(hours=SESSION_DURATION_HOURS)

    session = UserSession(
        user_id=user.id,
        token_hash=hash_session_token(token),
        expires_at=expires_at,
    )

    db.add(session)
    db.commit()
    set_session_cookie(response, token)

    return LoginResponse(
        access_token=token,
        expires_at=expires_at,
        user=user_response(user),
    )


@router.post(
    "/refresh",
    response_model=LoginResponse,
    responses={
        200: {"model": LoginResponse, "description": "Khôi phục và xoay vòng phiên đăng nhập"},
        401: {
            "model": ErrorResponse,
            "description": "Phiên không hợp lệ, hết hạn hoặc đã bị thu hồi",
        },
    },
)
def refresh_session(
    auth: Annotated[AuthenticatedSession, Depends(get_refresh_session)],
    db: Annotated[DBSession, Depends(get_db)],
    request: Request,
    response: Response,
) -> LoginResponse | JSONResponse:
    """Restore session after browser refresh using cookie or Bearer token and rotate token."""
    request_id = auth_request_id(request)
    ip_address = request.client.host if request.client else "unknown"
    retry_after = refresh_limiter.consume(f"{auth.user.id}:{ip_address}")
    if retry_after is not None:
        return login_error(
            "rate_limited",
            "Quá nhiều yêu cầu làm mới phiên. Hãy thử lại sau.",
            request_id,
            status.HTTP_429_TOO_MANY_REQUESTS,
            {"Retry-After": str(retry_after)},
        )
    new_token = create_session_token()
    new_expires_at = datetime.now(UTC) + timedelta(hours=SESSION_DURATION_HOURS)
    auth.session.token_hash = hash_session_token(new_token)
    auth.session.expires_at = new_expires_at
    db.commit()

    response.headers["X-Request-ID"] = request_id
    set_session_cookie(response, new_token)
    return LoginResponse(
        access_token=new_token,
        expires_at=new_expires_at,
        user=user_response(auth.user),
    )


@router.post(
    "/change-password",
    response_model=LoginResponse,
    responses={
        200: {"model": LoginResponse, "description": "Đổi mật khẩu thành công và xoay vòng phiên"},
        401: {
            "model": ErrorResponse,
            "description": "Mật khẩu hiện tại không đúng hoặc chưa đăng nhập",
        },
        422: {"model": ErrorResponse, "description": "Mật khẩu mới không hợp lệ"},
    },
)
def change_password(
    payload: ChangePasswordRequest,
    auth: Annotated[AuthenticatedSession, Depends(get_authenticated_session)],
    db: Annotated[DBSession, Depends(get_db)],
    request: Request,
    response: Response,
) -> LoginResponse | JSONResponse:
    """Allow an authenticated user to change their own password and revoke other sessions."""
    request_id = auth_request_id(request)
    response.headers["X-Request-ID"] = request_id
    if not verify_password(payload.current_password, auth.user.password_hash):
        return login_error(
            "invalid_credentials",
            "Mật khẩu hiện tại không đúng.",
            request_id,
            status.HTTP_401_UNAUTHORIZED,
        )
    if payload.current_password == payload.new_password:
        return login_error(
            "validation_error",
            "Mật khẩu mới phải khác mật khẩu hiện tại.",
            request_id,
            status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    now = datetime.now(UTC)
    new_token = create_session_token()
    new_expires_at = now + timedelta(hours=SESSION_DURATION_HOURS)

    auth.user.password_hash = hash_password(payload.new_password)
    # Revoke all other active sessions for this user while rotating the current one.
    db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == auth.user.id,
            UserSession.id != auth.session.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    auth.session.token_hash = hash_session_token(new_token)
    auth.session.expires_at = new_expires_at
    db.commit()

    set_session_cookie(response, new_token)
    return LoginResponse(
        access_token=new_token,
        expires_at=new_expires_at,
        user=user_response(auth.user),
    )


@router.get("/sessions", response_model=list[SessionSummary])
def list_my_sessions(
    auth: Annotated[AuthenticatedSession, Depends(get_authenticated_session)],
    db: Annotated[DBSession, Depends(get_db)],
    request: Request,
    response: Response,
) -> list[SessionSummary]:
    """List active sessions belonging to the current authenticated user."""
    response.headers["X-Request-ID"] = auth_request_id(request)
    now = datetime.now(UTC)
    rows = db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == auth.user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.created_at.desc())
    ).all()
    return [
        SessionSummary(
            id=str(item.id),
            created_at=item.created_at,
            expires_at=item.expires_at,
            is_current=item.id == auth.session.id,
        )
        for item in rows
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_my_session(
    session_id: UUID,
    auth: Annotated[AuthenticatedSession, Depends(get_authenticated_session)],
    db: Annotated[DBSession, Depends(get_db)],
    request: Request,
    response: Response,
):
    """Revoke one of the authenticated user's own active sessions."""
    request_id = auth_request_id(request)
    response.headers["X-Request-ID"] = request_id
    target = db.scalar(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == auth.user.id,
            UserSession.revoked_at.is_(None),
        )
    )
    if target is None:
        return login_error(
            "not_found",
            "Không tìm thấy phiên đăng nhập.",
            request_id,
            status.HTTP_404_NOT_FOUND,
        )
    target.revoked_at = datetime.now(UTC)
    db.commit()
    if target.id == auth.session.id:
        clear_session_cookie(response)
    return None


@router.get(
    "/me",
    response_model=UserResponse,
    responses={
        200: {"model": UserResponse, "description": "Thông tin phiên người dùng hiện tại"},
        401: {
            "model": ErrorResponse,
            "description": "Token không hợp lệ, hết hạn hoặc đã bị thu hồi",
        },
    },
)
def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
    request: Request,
    response: Response,
):
    response.headers["X-Request-ID"] = auth_request_id(request)
    return user_response(current_user)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        204: {"description": "Đăng xuất thành công, session token bị thu hồi"},
        401: {
            "model": ErrorResponse,
            "description": "Token không hợp lệ, hết hạn hoặc đã bị thu hồi",
        },
    },
)
def logout(
    auth: Annotated[AuthenticatedSession, Depends(get_refresh_session)],
    db: Annotated[DBSession, Depends(get_db)],
    request: Request,
    response: Response,
):
    auth.session.revoked_at = datetime.now(UTC)
    db.commit()
    clear_session_cookie(response)
    response.headers["X-Request-ID"] = auth_request_id(request)
    return None
