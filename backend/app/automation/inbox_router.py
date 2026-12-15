"""User-facing personal web inbox API endpoints (N5-NC9).

Strictly scoped to the authenticated session user (``current_user.id``).
Cross-user access is blocked, pagination uses stable keyset cursors, read state
is decoupled from email delivery, and deep links re-check ``IncidentPolicy``.
"""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user, get_db
from app.auth.policy import Principal, get_principal
from app.automation.inbox import InboxRepository, InboxService
from app.automation.schemas import (
    InboxListResponse,
    InboxMarkAllReadResponse,
    InboxMarkReadResponse,
    InboxNotificationDTO,
    InboxNotificationKind,
    InboxOpenLinkResponse,
    InboxUnreadCountResponse,
)
from app.models import User


def _request_id(request: Request) -> uuid.UUID:
    try:
        return uuid.UUID(request.headers.get("X-Request-ID", ""))
    except ValueError:
        return uuid.uuid4()


def _error_response(
    status_code: int,
    code: str,
    message: str,
    request_id: uuid.UUID,
    details: list[dict[str, str]] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or [],
                "request_id": str(request_id),
            }
        },
        headers={"X-Request-ID": str(request_id)},
    )


class InboxRoute(APIRoute):
    """Route handler formatting validation and DB errors per API contract."""

    def get_route_handler(self):
        original = super().get_route_handler()

        async def handle(request: Request):
            try:
                return await original(request)
            except RequestValidationError as exc:
                details = [
                    {"field": ".".join(map(str, err["loc"])), "reason": err["type"]}
                    for err in exc.errors()
                ]
                return _error_response(
                    422,
                    "validation_error",
                    "Invalid inbox request",
                    _request_id(request),
                    details,
                )
            except SQLAlchemyError:
                return _error_response(
                    503,
                    "service_unavailable",
                    "Database unavailable",
                    _request_id(request),
                )

        return handle


router = APIRouter(prefix="/api/v1/inbox", tags=["inbox"], route_class=InboxRoute)

CurrentUser = Annotated[User, Depends(get_current_user)]
CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
DbSession = Annotated[Session, Depends(get_db)]


def _encode_inbox_cursor(created_at: datetime, record_id: uuid.UUID) -> str:
    utc_dt = created_at if created_at.tzinfo is not None else created_at.replace(tzinfo=UTC)
    payload = json.dumps(
        [utc_dt.astimezone(UTC).isoformat(), str(record_id)],
        separators=(",", ":"),
    )
    return base64.urlsafe_b64encode(payload.encode("ascii")).decode("ascii").rstrip("=")


def _decode_inbox_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    if not cursor or len(cursor) > 512:
        raise ValueError("Invalid cursor")
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        data = json.loads(raw.decode("ascii"))
        if not isinstance(data, list) or len(data) != 2:
            raise ValueError("Invalid cursor structure")
        dt_str, id_str = data
        dt = datetime.fromisoformat(str(dt_str))
        if dt.tzinfo is None or dt.utcoffset() is None:
            raise ValueError("Cursor timestamp missing timezone")
        return dt.astimezone(UTC), uuid.UUID(str(id_str))
    except (ValueError, TypeError, UnicodeDecodeError, binascii.Error) as exc:
        raise ValueError("Invalid inbox pagination cursor") from exc


@router.get("", response_model=InboxListResponse)
def list_personal_inbox(
    request: Request,
    response: Response,
    current_user: CurrentUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query()] = None,
    unread_only: Annotated[bool, Query()] = False,
    is_read: Annotated[bool | None, Query()] = None,
    kind: Annotated[InboxNotificationKind | None, Query()] = None,
):
    """GET /api/v1/inbox - List personal inbox notifications for the authenticated user."""
    req_id = _request_id(request)
    if unread_only and is_read is True:
        return _error_response(
            422,
            "validation_error",
            "Conflicting unread_only and is_read parameters",
            req_id,
        )

    before_created_at: datetime | None = None
    before_id: uuid.UUID | None = None
    if cursor is not None:
        try:
            before_created_at, before_id = _decode_inbox_cursor(cursor)
        except ValueError:
            return _error_response(422, "validation_error", "Invalid cursor", req_id)

    effective_read_filter = False if unread_only else is_read
    repo = InboxRepository(db)
    rows = repo.list_for_user(
        current_user.id,
        is_read=effective_read_filter,
        kind=kind.value if kind is not None else None,
        limit=limit + 1,
        before_created_at=before_created_at,
        before_id=before_id,
    )

    has_next = len(rows) > limit
    page = rows[:limit]
    next_cursor = (
        _encode_inbox_cursor(page[-1].created_at, page[-1].id) if has_next and page else None
    )
    unread_count = repo.count_unread(current_user.id)

    response.headers["X-Request-ID"] = str(req_id)
    return InboxListResponse(
        items=[InboxNotificationDTO.model_validate(item) for item in page],
        next_cursor=next_cursor,
        unread_count=unread_count,
    )


@router.get("/unread-count", response_model=InboxUnreadCountResponse)
def get_personal_inbox_unread_count(
    request: Request,
    response: Response,
    current_user: CurrentUser,
    db: DbSession,
):
    """GET /api/v1/inbox/unread-count - Return unread notification count for current user."""
    req_id = _request_id(request)
    count = InboxRepository(db).count_unread(current_user.id)
    response.headers["X-Request-ID"] = str(req_id)
    return InboxUnreadCountResponse(unread_count=count)


@router.post("/read-all", response_model=InboxMarkAllReadResponse)
def mark_all_inbox_read(
    request: Request,
    response: Response,
    current_user: CurrentUser,
    db: DbSession,
):
    """POST /api/v1/inbox/read-all - Mark all unread inbox items read without affecting email."""
    req_id = _request_id(request)
    repo = InboxRepository(db)
    updated_count = repo.mark_all_read(current_user.id)
    db.commit()
    response.headers["X-Request-ID"] = str(req_id)
    return InboxMarkAllReadResponse(updated_count=updated_count, unread_count=0)


@router.get("/{notification_id}", response_model=InboxNotificationDTO)
def get_personal_inbox_item(
    notification_id: uuid.UUID,
    request: Request,
    response: Response,
    current_user: CurrentUser,
    db: DbSession,
):
    """GET /api/v1/inbox/{id} - Fetch one inbox notification owned by current user."""
    req_id = _request_id(request)
    record = InboxRepository(db).get_for_user(notification_id, current_user.id)
    if record is None:
        return _error_response(404, "not_found", "Inbox notification not found", req_id)
    response.headers["X-Request-ID"] = str(req_id)
    return InboxNotificationDTO.model_validate(record)


@router.post("/{notification_id}/read", response_model=InboxMarkReadResponse)
def mark_inbox_item_read(
    notification_id: uuid.UUID,
    request: Request,
    response: Response,
    current_user: CurrentUser,
    db: DbSession,
):
    """POST /api/v1/inbox/{id}/read - Mark an inbox notification read idempotently."""
    req_id = _request_id(request)
    record = InboxRepository(db).mark_read(notification_id, current_user.id)
    if record is None:
        return _error_response(404, "not_found", "Inbox notification not found", req_id)
    db.commit()
    assert record.read_at is not None
    response.headers["X-Request-ID"] = str(req_id)
    return InboxMarkReadResponse(id=record.id, is_read=record.is_read, read_at=record.read_at)


@router.get("/{notification_id}/open", response_model=InboxOpenLinkResponse)
def open_personal_inbox_deep_link(
    notification_id: uuid.UUID,
    request: Request,
    response: Response,
    principal: CurrentPrincipal,
    db: DbSession,
):
    """GET /api/v1/inbox/{id}/open - Re-verify IncidentPolicy before resolving deep link."""
    req_id = _request_id(request)
    resolved = InboxService(db).open_deep_link(
        notification_id=notification_id,
        principal=principal,
    )
    if resolved is None:
        return _error_response(404, "not_found", "Inbox notification target not found", req_id)
    record, deep_link = resolved
    response.headers["X-Request-ID"] = str(req_id)
    return InboxOpenLinkResponse(
        notification_id=record.id,
        incident_id=record.incident_id,
        deep_link=deep_link,
        can_access=True,
    )
