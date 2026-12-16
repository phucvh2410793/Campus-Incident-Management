"""Personal web inbox notification mapping, safety guards, and storage (N5-NC9).

Implements:
- Canonical Event -> Inbox DTO + recipient mapping rules (backed by fixtures).
- Strict safety guard preventing evidence, private descriptions/answers, internal
  notes, raw secrets, or staff-only portal links from leaking into inbox payloads.
- Atomic deduplication by (event_id, recipient_user_id) so retries/replays never
  create duplicate inbox items.
- Complete separation between inbox read state (is_read / read_at) and email
  delivery status (notifications table).
- Live permission re-verification when opening deep links.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.automation.models import InboxNotification, OutboxEvent
from app.automation.notifications import (
    PROHIBITED_FILE_PATTERNS,
    PROHIBITED_INTERNAL_PATTERNS,
    PROHIBITED_SECRET_PATTERNS,
    PROHIBITED_STAFF_LINK_FOR_REPORTER,
    VALID_PUBLIC_STATES,
)
from app.automation.schemas import (
    EventType,
    InboxEventMappingRule,
    InboxNotificationKind,
)

if TYPE_CHECKING:
    from app.auth.policy import Principal
    from app.incidents.models import Incident
    from app.models import User

DEEP_LINK_RE = re.compile(r"^/(?:staff/)?incidents/[0-9a-fA-F-]{36}$")

PROHIBITED_INBOX_EVIDENCE_PATTERNS = [
    re.compile(r"\bprivate_evidence\b", re.IGNORECASE),
    re.compile(r"\bevidence\b", re.IGNORECASE),
    re.compile(r"\bstorage_key\b", re.IGNORECASE),
    re.compile(r"\bfile_path\b", re.IGNORECASE),
]

CATEGORY_LABELS: dict[str, str] = {
    "water_leak": "Rò rỉ nước",
    "electrical_hazard": "Sự cố điện & an toàn",
    "phishing": "An toàn thông tin / Phishing",
}

EVENT_INBOX_MAPPING_RULES: tuple[InboxEventMappingRule, ...] = (
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_REPORTED,
        kind=InboxNotificationKind.INCIDENT_REPORTED,
        target_role="reporter",
        portal="reporter",
        deep_link_template="/incidents/{incident_id}",
        condition="always",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_REPORTED,
        kind=InboxNotificationKind.TRIAGE_REQUIRED,
        target_role="triage_manager",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="triage_required == true",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_REPORTED,
        kind=InboxNotificationKind.P1_ALERT,
        target_role="department_manager",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="triage_required == false and priority == 'p1'",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_ASSIGNED,
        kind=InboxNotificationKind.INCIDENT_ASSIGNED,
        target_role="assigned_handler",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="assigned_handler_id != null",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_ASSIGNED,
        kind=InboxNotificationKind.INCIDENT_ASSIGNED,
        target_role="department_manager",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="assigned_handler_id == null",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_PRIORITY_CHANGED,
        kind=InboxNotificationKind.P1_ALERT,
        target_role="department_manager",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="priority == 'p1'",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_PRIORITY_CHANGED,
        kind=InboxNotificationKind.P1_ALERT,
        target_role="assigned_handler",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="priority == 'p1' and assigned_handler_id != null",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_PRIORITY_CHANGED,
        kind=InboxNotificationKind.PRIORITY_CHANGED,
        target_role="assigned_handler",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="priority != 'p1' and assigned_handler_id != null",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_PRIORITY_CHANGED,
        kind=InboxNotificationKind.PRIORITY_CHANGED,
        target_role="department_manager",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="priority != 'p1' and assigned_handler_id == null",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_STATE_CHANGED,
        kind=InboxNotificationKind.PUBLIC_STATE_UPDATED,
        target_role="reporter",
        portal="reporter",
        deep_link_template="/incidents/{incident_id}",
        condition=(
            "public_state in ('reported','assigned','in_progress','resolved','closed','reopened')"
        ),
    ),
    InboxEventMappingRule(
        event_type=EventType.SLA_ESCALATED,
        kind=InboxNotificationKind.SLA_ESCALATED,
        target_role="department_manager",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="always",
    ),
    InboxEventMappingRule(
        event_type=EventType.SLA_ESCALATED,
        kind=InboxNotificationKind.SLA_ESCALATED,
        target_role="assigned_handler",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="assigned_handler_id != null",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_COMMENTED,
        kind=InboxNotificationKind.PUBLIC_COMMENT_ADDED,
        target_role="reporter",
        portal="reporter",
        deep_link_template="/incidents/{incident_id}",
        condition="visibility == 'public' and author_role != 'reporter'",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_COMMENTED,
        kind=InboxNotificationKind.PUBLIC_COMMENT_ADDED,
        target_role="assigned_handler",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="visibility == 'public' and author_role == 'reporter'",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_COMMENTED,
        kind=InboxNotificationKind.INTERNAL_NOTE_ADDED,
        target_role="assigned_handler",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="visibility == 'internal'",
    ),
    InboxEventMappingRule(
        event_type=EventType.INCIDENT_SUPPLEMENTED,
        kind=InboxNotificationKind.INCIDENT_SUPPLEMENTED,
        target_role="assigned_handler",
        portal="staff",
        deep_link_template="/staff/incidents/{incident_id}",
        condition="always",
    ),
)

KIND_PRIORITY: dict[InboxNotificationKind, int] = {
    InboxNotificationKind.P1_ALERT: 100,
    InboxNotificationKind.SLA_ESCALATED: 90,
    InboxNotificationKind.TRIAGE_REQUIRED: 80,
    InboxNotificationKind.INCIDENT_ASSIGNED: 70,
    InboxNotificationKind.PRIORITY_CHANGED: 60,
    InboxNotificationKind.PUBLIC_STATE_UPDATED: 50,
    InboxNotificationKind.INCIDENT_REPORTED: 40,
    InboxNotificationKind.INCIDENT_SUPPLEMENTED: 30,
    InboxNotificationKind.PUBLIC_COMMENT_ADDED: 20,
    InboxNotificationKind.INTERNAL_NOTE_ADDED: 10,
    InboxNotificationKind.INFORMATION_REQUESTED: 25,
    InboxNotificationKind.INFORMATION_REPLIED: 25,
    InboxNotificationKind.RESOLUTION_FEEDBACK: 25,
    InboxNotificationKind.LOCATION_CORRECTED: 25,
}


class InboxSecurityError(ValueError):
    """Raised when an inbox payload contains prohibited or sensitive content."""


@dataclass(frozen=True)
class PreparedInboxNotification:
    """Validated personal inbox item ready for deduplicated persistence."""

    event_id: uuid.UUID
    event_type: str
    kind: InboxNotificationKind
    incident_id: uuid.UUID
    recipient_user_id: uuid.UUID
    recipient_role: str
    title: str
    summary: str
    deep_link: str
    occurred_at: datetime


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _normalize_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def validate_inbox_safety(
    *,
    kind: InboxNotificationKind,
    recipient_role: str,
    title: str,
    summary: str,
    deep_link: str,
    private_snippets: Iterable[str] = (),
) -> None:
    """Enforce strict privacy and security rules on personal inbox payloads.

    Guarantees:
    - Relative deep links only (/incidents/{uuid} or /staff/incidents/{uuid}).
    - Reporters NEVER receive /staff/* portal links or internal-only kinds.
    - NO secrets, evidence/file references, internal notes, or raw private text.
    """
    if "\r" in title or "\n" in title:
        raise InboxSecurityError("Prohibited newline in inbox notification title")
    if "\r" in deep_link or "\n" in deep_link:
        raise InboxSecurityError("Prohibited newline in inbox notification deep_link")
    if not DEEP_LINK_RE.match(deep_link):
        raise InboxSecurityError(f"Invalid inbox deep_link format: '{deep_link}'")

    if recipient_role == "reporter" and kind == InboxNotificationKind.INTERNAL_NOTE_ADDED:
        raise InboxSecurityError("Reporter cannot receive internal note inbox notifications")

    combined = "\n".join((title, summary, deep_link))

    for pattern in PROHIBITED_SECRET_PATTERNS:
        match = pattern.search(combined)
        if match:
            raise InboxSecurityError(
                f"Prohibited secret pattern detected in inbox payload: '{match.group(0)}'"
            )

    for pattern in PROHIBITED_FILE_PATTERNS + PROHIBITED_INBOX_EVIDENCE_PATTERNS:
        match = pattern.search(combined)
        if match:
            raise InboxSecurityError(
                f"Prohibited evidence/file pattern detected in inbox payload: '{match.group(0)}'"
            )

    for pattern in PROHIBITED_INTERNAL_PATTERNS:
        match = pattern.search(combined)
        if match:
            raise InboxSecurityError(
                f"Prohibited internal note detected in inbox payload: '{match.group(0)}'"
            )

    if recipient_role == "reporter" or kind in (
        InboxNotificationKind.INCIDENT_REPORTED,
        InboxNotificationKind.PUBLIC_STATE_UPDATED,
    ):
        match = PROHIBITED_STAFF_LINK_FOR_REPORTER.search(combined)
        if match:
            raise InboxSecurityError(
                f"Prohibited staff portal link detected for reporter: '{match.group(0)}'"
            )

    for snippet in private_snippets:
        clean = snippet.strip()
        if len(clean) >= 8 and clean.casefold() in combined.casefold():
            raise InboxSecurityError("Prohibited private incident text leaked into inbox payload")


def build_inbox_notification_payload(
    *,
    event_id: uuid.UUID,
    event_type: EventType | str,
    kind: InboxNotificationKind,
    incident_id: uuid.UUID,
    recipient_user_id: uuid.UUID,
    recipient_role: str,
    occurred_at: datetime,
    category: str | None = None,
    priority: str | None = None,
    department_name: str | None = None,
    public_state: str | None = None,
    private_snippets: Iterable[str] = (),
) -> PreparedInboxNotification:
    """Build and validate a privacy-safe inbox notification payload."""
    event_type_str = event_type.value if isinstance(event_type, EventType) else str(event_type)
    short_id = str(incident_id)[:8]
    cat_label = CATEGORY_LABELS.get(category or "", "Sự cố khuôn viên")
    dept_label = (department_name or "Bộ phận xử lý").strip() or "Bộ phận xử lý"
    priority_label = (priority or "P2").upper()

    is_reporter_portal = recipient_role == "reporter" or kind in (
        InboxNotificationKind.INCIDENT_REPORTED,
        InboxNotificationKind.PUBLIC_STATE_UPDATED,
    )
    deep_link = (
        f"/incidents/{incident_id}" if is_reporter_portal else f"/staff/incidents/{incident_id}"
    )

    if kind == InboxNotificationKind.INCIDENT_REPORTED:
        title = f"[CIM] Đã tiếp nhận sự cố #{short_id}"
        summary = f"Báo cáo danh mục {cat_label} đã được tiếp nhận và đang chờ xử lý."
    elif kind == InboxNotificationKind.INCIDENT_ASSIGNED:
        title = f"[CIM] Phân công xử lý sự cố #{short_id}"
        summary = f"Sự cố thuộc {dept_label} (mức {priority_label}) đã được phân công xử lý."
    elif kind == InboxNotificationKind.P1_ALERT:
        title = f"[CIM KHẨN CẤP] Sự cố P1 #{short_id}"
        summary = f"Sự cố khẩn cấp P1 tại {dept_label} cần được kiểm tra và điều phối ngay."
    elif kind == InboxNotificationKind.PUBLIC_STATE_UPDATED:
        clean_state = (public_state or "").lower().strip()
        if clean_state not in VALID_PUBLIC_STATES:
            raise ValueError(f"Invalid public state for inbox notification: '{public_state}'")
        state_label = VALID_PUBLIC_STATES[clean_state]
        title = f"[CIM] Cập nhật sự cố #{short_id}: {state_label}"
        summary = f"Trạng thái sự cố của bạn đã chuyển sang: {state_label}."
    elif kind == InboxNotificationKind.PRIORITY_CHANGED:
        title = f"[CIM] Cập nhật ưu tiên sự cố #{short_id}"
        summary = f"Mức ưu tiên của sự cố #{short_id} đã được cập nhật thành {priority_label}."
    elif kind == InboxNotificationKind.SLA_ESCALATED:
        title = f"[CIM SLA] Cảnh báo quá hạn tiếp nhận #{short_id}"
        summary = (
            f"Sự cố #{short_id} (mức {priority_label}) đã quá hạn SLA tiếp nhận và được nâng cấp."
        )
    elif kind == InboxNotificationKind.TRIAGE_REQUIRED:
        title = f"[CIM] Cần phân loại thủ công sự cố #{short_id}"
        summary = f"Sự cố #{short_id} cần quản lý xem xét và điều phối bộ phận phù hợp."
    elif kind == InboxNotificationKind.PUBLIC_COMMENT_ADDED:
        title = f"[CIM] Phản hồi công khai mới #{short_id}"
        summary = f"Sự cố #{short_id} vừa có phản hồi công khai mới."
    elif kind == InboxNotificationKind.INTERNAL_NOTE_ADDED:
        title = f"[CIM] Cập nhật xử lý sự cố #{short_id}"
        summary = f"Sự cố #{short_id} có cập nhật trao đổi mới từ nhân viên xử lý."
    elif kind == InboxNotificationKind.INFORMATION_REQUESTED:
        title, summary = "Yêu cầu bổ sung thông tin", "Mở báo cáo để xem và trả lời yêu cầu."
    elif kind == InboxNotificationKind.INFORMATION_REPLIED:
        title, summary = "Người báo đã trả lời", "Mở hồ sơ để xem thông tin được bổ sung."
    elif kind == InboxNotificationKind.RESOLUTION_FEEDBACK:
        title, summary = "Phản hồi về kết quả xử lý", "Mở hồ sơ để xem phản hồi của người báo."
    elif kind == InboxNotificationKind.LOCATION_CORRECTED:
        title, summary = "Vị trí đã được đính chính", "Mở hồ sơ để xem vị trí mới."
    elif kind == InboxNotificationKind.INCIDENT_SUPPLEMENTED:
        title = f"[CIM] Bổ sung thông tin sự cố #{short_id}"
        summary = f"Người báo cáo vừa bổ sung thông tin mới cho sự cố #{short_id}."
    else:
        raise ValueError(f"Unsupported inbox notification kind: '{kind}'")

    validate_inbox_safety(
        kind=kind,
        recipient_role=recipient_role,
        title=title,
        summary=summary,
        deep_link=deep_link,
        private_snippets=private_snippets,
    )

    return PreparedInboxNotification(
        event_id=event_id,
        event_type=event_type_str,
        kind=kind,
        incident_id=incident_id,
        recipient_user_id=recipient_user_id,
        recipient_role=recipient_role,
        title=title,
        summary=summary,
        deep_link=deep_link,
        occurred_at=_normalize_utc(occurred_at) or _utc_now(),
    )


def _active_department_managers(db: Session, department_id: uuid.UUID | None) -> list[User]:
    from app.models import User

    if department_id is None:
        return []
    stmt = (
        sa.select(User)
        .where(
            User.department_id == department_id,
            User.role == "department_manager",
            User.is_active.is_(True),
        )
        .order_by(User.id.asc())
    )
    return list(db.scalars(stmt).all())


def _active_user(db: Session, user_id: uuid.UUID | None) -> User | None:
    from app.models import User

    if user_id is None:
        return None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return user


def resolve_inbox_targets(
    db: Session,
    *,
    event_id: uuid.UUID,
    event_type: EventType | str,
    incident: Incident,
    occurred_at: datetime,
    metadata: dict[str, Any] | None = None,
) -> list[PreparedInboxNotification]:
    """Resolve deduplicated inbox notification payloads for an incident event."""
    from app.models import Department

    ev_type = EventType(event_type) if not isinstance(event_type, EventType) else event_type
    extra = metadata or {}

    dept_name: str | None = None
    if incident.department_id is not None:
        dept = db.get(Department, incident.department_id)
        if dept is not None:
            dept_name = dept.name

    private_snippets: list[str] = [incident.description]
    for val in (incident.answers or {}).values():
        if isinstance(val, str) and len(val.strip()) >= 8:
            private_snippets.append(val)

    candidates: list[tuple[User, InboxNotificationKind, str]] = []

    reporter = _active_user(db, incident.reporter_id)
    handler = _active_user(db, incident.assigned_handler_id)
    managers = _active_department_managers(db, incident.department_id)

    if ev_type == EventType.INCIDENT_REPORTED:
        if reporter is not None:
            candidates.append((reporter, InboxNotificationKind.INCIDENT_REPORTED, "reporter"))
        if incident.triage_required:
            for mgr in managers:
                candidates.append((mgr, InboxNotificationKind.TRIAGE_REQUIRED, mgr.role))
        elif incident.priority == "p1":
            for mgr in managers:
                candidates.append((mgr, InboxNotificationKind.P1_ALERT, mgr.role))

    elif ev_type == EventType.INCIDENT_ASSIGNED:
        if handler is not None:
            candidates.append((handler, InboxNotificationKind.INCIDENT_ASSIGNED, handler.role))
        else:
            for mgr in managers:
                candidates.append((mgr, InboxNotificationKind.INCIDENT_ASSIGNED, mgr.role))

    elif ev_type == EventType.INCIDENT_PRIORITY_CHANGED:
        if incident.priority == "p1":
            for mgr in managers:
                candidates.append((mgr, InboxNotificationKind.P1_ALERT, mgr.role))
            if handler is not None:
                candidates.append((handler, InboxNotificationKind.P1_ALERT, handler.role))
        else:
            if handler is not None:
                candidates.append((handler, InboxNotificationKind.PRIORITY_CHANGED, handler.role))
            else:
                for mgr in managers:
                    candidates.append((mgr, InboxNotificationKind.PRIORITY_CHANGED, mgr.role))

    elif ev_type == EventType.INCIDENT_STATE_CHANGED:
        if reporter is not None:
            candidates.append((reporter, InboxNotificationKind.PUBLIC_STATE_UPDATED, "reporter"))

    elif ev_type == EventType.SLA_ESCALATED:
        for mgr in managers:
            candidates.append((mgr, InboxNotificationKind.SLA_ESCALATED, mgr.role))
        if handler is not None:
            candidates.append((handler, InboxNotificationKind.SLA_ESCALATED, handler.role))

    elif ev_type == EventType.INCIDENT_COMMENTED:
        visibility = str(extra.get("visibility", "public")).lower().strip()
        author_role = str(extra.get("author_role", "reporter")).lower().strip()
        if visibility == "internal":
            if handler is not None:
                candidates.append(
                    (handler, InboxNotificationKind.INTERNAL_NOTE_ADDED, handler.role)
                )
            for mgr in managers:
                candidates.append((mgr, InboxNotificationKind.INTERNAL_NOTE_ADDED, mgr.role))
        elif author_role == "reporter":
            if handler is not None:
                candidates.append(
                    (handler, InboxNotificationKind.PUBLIC_COMMENT_ADDED, handler.role)
                )
            else:
                for mgr in managers:
                    candidates.append((mgr, InboxNotificationKind.PUBLIC_COMMENT_ADDED, mgr.role))
        else:
            if reporter is not None:
                candidates.append(
                    (reporter, InboxNotificationKind.PUBLIC_COMMENT_ADDED, "reporter")
                )

    elif ev_type == EventType.INCIDENT_SUPPLEMENTED:
        if handler is not None:
            candidates.append((handler, InboxNotificationKind.INCIDENT_SUPPLEMENTED, handler.role))
        else:
            for mgr in managers:
                candidates.append((mgr, InboxNotificationKind.INCIDENT_SUPPLEMENTED, mgr.role))

    elif ev_type == EventType.INFORMATION_REQUESTED:
        if reporter is not None:
            candidates.append((reporter, InboxNotificationKind.INFORMATION_REQUESTED, "reporter"))

    elif ev_type in {EventType.INFORMATION_REPLIED, EventType.RESOLUTION_FEEDBACK}:
        kind = (
            InboxNotificationKind.INFORMATION_REPLIED
            if ev_type == EventType.INFORMATION_REPLIED
            else InboxNotificationKind.RESOLUTION_FEEDBACK
        )
        for recipient in ([handler] if handler is not None else managers):
            candidates.append((recipient, kind, recipient.role))

    elif ev_type == EventType.LOCATION_CORRECTED:
        if reporter is not None:
            candidates.append((reporter, InboxNotificationKind.LOCATION_CORRECTED, "reporter"))
        for recipient in ([handler] if handler is not None else managers):
            candidates.append(
                (recipient, InboxNotificationKind.LOCATION_CORRECTED, recipient.role)
            )

    # Dedupe by recipient_user_id, keeping highest-priority kind per (event_id, user)
    best_by_user: dict[uuid.UUID, tuple[User, InboxNotificationKind, str]] = {}
    for user, kind, effective_role in candidates:
        if str(user.id) == extra.get("actor_id"):
            continue
        existing = best_by_user.get(user.id)
        if existing is None or KIND_PRIORITY[kind] > KIND_PRIORITY[existing[1]]:
            best_by_user[user.id] = (user, kind, effective_role)

    public_state = extra.get("public_state")
    if ev_type == EventType.INCIDENT_STATE_CHANGED and public_state is None:
        public_state = incident.status

    prepared: list[PreparedInboxNotification] = []
    for user, kind, effective_role in best_by_user.values():
        prepared.append(
            build_inbox_notification_payload(
                event_id=event_id,
                event_type=ev_type,
                kind=kind,
                incident_id=incident.id,
                recipient_user_id=user.id,
                recipient_role=effective_role,
                occurred_at=occurred_at,
                category=incident.category,
                priority=incident.priority,
                department_name=dept_name,
                public_state=public_state,
                private_snippets=private_snippets,
            )
        )
    return prepared


class InboxRepository:
    """Repository managing personal web inbox notifications (N5-NC9)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def create_if_absent(
        self,
        item: PreparedInboxNotification,
        *,
        now: datetime | None = None,
    ) -> tuple[InboxNotification, bool]:
        """Insert inbox notification idempotently using (event_id, recipient_user_id).

        If an item already exists for (event_id, recipient_user_id), returns
        (existing, False) without modifying is_read or read_at.
        """
        stmt = sa.select(InboxNotification).where(
            InboxNotification.event_id == item.event_id,
            InboxNotification.recipient_user_id == item.recipient_user_id,
        )
        existing = self.session.scalars(stmt).first()
        if existing is not None:
            return existing, False

        current_time = _normalize_utc(now) or _utc_now()
        dialect_name = self.session.get_bind().dialect.name
        if dialect_name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        elif dialect_name == "sqlite":
            from sqlalchemy.dialects.sqlite import insert
        else:
            raise RuntimeError(f"Unsupported inbox database dialect: {dialect_name}")

        new_id = uuid.uuid4()
        insert_stmt = insert(InboxNotification).values(
            id=new_id,
            event_id=item.event_id,
            event_type=item.event_type,
            kind=item.kind.value,
            incident_id=item.incident_id,
            recipient_user_id=item.recipient_user_id,
            recipient_role=item.recipient_role,
            title=item.title,
            summary=item.summary,
            deep_link=item.deep_link,
            is_read=False,
            read_at=None,
            occurred_at=item.occurred_at,
            created_at=current_time,
            updated_at=current_time,
        )
        if dialect_name == "postgresql":
            insert_stmt = insert_stmt.on_conflict_do_nothing(
                constraint="uq_inbox_notifications_event_recipient"
            )
        else:
            insert_stmt = insert_stmt.on_conflict_do_nothing(
                index_elements=["event_id", "recipient_user_id"]
            )
        insert_stmt = insert_stmt.returning(InboxNotification.id)
        inserted_id = self.session.scalar(insert_stmt)
        if inserted_id is not None:
            record = self.session.get(InboxNotification, inserted_id)
            assert record is not None
            return record, True

        existing = self.session.scalars(stmt).first()
        assert existing is not None
        return existing, False

    def list_for_user(
        self,
        recipient_user_id: uuid.UUID,
        *,
        is_read: bool | None = None,
        kind: str | None = None,
        limit: int = 20,
        before_created_at: datetime | None = None,
        before_id: uuid.UUID | None = None,
    ) -> list[InboxNotification]:
        """List inbox notifications strictly scoped to recipient_user_id, newest first."""
        stmt = sa.select(InboxNotification).where(
            InboxNotification.recipient_user_id == recipient_user_id
        )
        if is_read is not None:
            stmt = stmt.where(InboxNotification.is_read.is_(is_read))
        if kind is not None:
            stmt = stmt.where(InboxNotification.kind == kind)

        if before_created_at is not None and before_id is not None:
            stmt = stmt.where(
                sa.or_(
                    InboxNotification.created_at < before_created_at,
                    sa.and_(
                        InboxNotification.created_at == before_created_at,
                        InboxNotification.id < before_id,
                    ),
                )
            )

        stmt = stmt.order_by(
            InboxNotification.created_at.desc(),
            InboxNotification.id.desc(),
        ).limit(limit)
        return list(self.session.scalars(stmt).all())

    def count_unread(self, recipient_user_id: uuid.UUID) -> int:
        count = self.session.scalar(
            sa.select(sa.func.count(InboxNotification.id)).where(
                InboxNotification.recipient_user_id == recipient_user_id,
                InboxNotification.is_read.is_(False),
            )
        )
        return int(count or 0)

    def get_for_user(
        self,
        notification_id: uuid.UUID,
        recipient_user_id: uuid.UUID,
    ) -> InboxNotification | None:
        return self.session.scalar(
            sa.select(InboxNotification).where(
                InboxNotification.id == notification_id,
                InboxNotification.recipient_user_id == recipient_user_id,
            )
        )

    def mark_read(
        self,
        notification_id: uuid.UUID,
        recipient_user_id: uuid.UUID,
        *,
        now: datetime | None = None,
    ) -> InboxNotification | None:
        """Mark a single inbox item read without touching email notifications."""
        record = self.get_for_user(notification_id, recipient_user_id)
        if record is None:
            return None
        if record.is_read:
            return record
        current_time = _normalize_utc(now) or _utc_now()
        record.is_read = True
        record.read_at = current_time
        record.updated_at = current_time
        self.session.flush()
        return record

    def mark_all_read(
        self,
        recipient_user_id: uuid.UUID,
        *,
        now: datetime | None = None,
    ) -> int:
        """Mark all unread inbox items for a user read without touching email status."""
        current_time = _normalize_utc(now) or _utc_now()
        result = self.session.execute(
            sa.update(InboxNotification)
            .where(
                InboxNotification.recipient_user_id == recipient_user_id,
                InboxNotification.is_read.is_(False),
            )
            .values(
                is_read=True,
                read_at=current_time,
                updated_at=current_time,
            )
            .execution_options(synchronize_session="fetch")
        )
        self.session.flush()
        return int(result.rowcount or 0)


class InboxService:
    """High-level orchestration for materializing and opening inbox items."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.repo = InboxRepository(session)

    def materialize_outbox_event(
        self,
        outbox_event: OutboxEvent,
        *,
        now: datetime | None = None,
    ) -> list[tuple[InboxNotification, bool]]:
        """Create deduplicated personal inbox notifications for an OutboxEvent."""
        from app.incidents.models import Incident

        inspector = sa.inspect(self.session.connection())
        if not inspector.has_table("incidents"):
            return []

        incident = self.session.get(Incident, outbox_event.incident_id)
        if incident is None:
            return []

        return self.materialize_for_incident(
            event_id=outbox_event.id,
            event_type=outbox_event.event_type,
            incident=incident,
            occurred_at=outbox_event.occurred_at,
            metadata=outbox_event.payload or {},
            now=now,
        )

    def materialize_for_incident(
        self,
        *,
        event_id: uuid.UUID,
        event_type: EventType | str,
        incident: Incident,
        occurred_at: datetime,
        metadata: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> list[tuple[InboxNotification, bool]]:
        if not sa.inspect(self.session.connection()).has_table("inbox_notifications"):
            return []
        targets = resolve_inbox_targets(
            self.session,
            event_id=event_id,
            event_type=event_type,
            incident=incident,
            occurred_at=occurred_at,
            metadata=metadata,
        )
        results: list[tuple[InboxNotification, bool]] = []
        for target in targets:
            record, created = self.repo.create_if_absent(target, now=now)
            results.append((record, created))
        return results

    def open_deep_link(
        self,
        *,
        notification_id: uuid.UUID,
        principal: Principal,
    ) -> tuple[InboxNotification, str] | None:
        """Verify inbox ownership AND live IncidentPolicy permission for the deep link."""
        from app.auth.policy import IncidentPolicy
        from app.incidents.models import Incident

        user_id = uuid.UUID(principal.user_id)
        record = self.repo.get_for_user(notification_id, user_id)
        if record is None:
            return None

        incident = self.session.get(Incident, record.incident_id)
        if incident is None:
            return None

        policy = IncidentPolicy()
        if not policy.can_view(principal, incident):
            return None

        # Re-evaluate deep link portal scope against current user permissions
        resolved_link = (
            f"/staff/incidents/{incident.id}"
            if policy.can_operate(principal, incident) and record.deep_link.startswith("/staff/")
            else f"/incidents/{incident.id}"
        )
        return record, resolved_link
