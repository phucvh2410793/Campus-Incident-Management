"""Notification claim, email formatting and test email dispatch (N5 W6 & W7).

Implements:
- Notification claim idempotency via key (event_id, kind, recipient_user_id).
- Safe test email formatting for reported, assigned, and P1 alerts.
- Strict security guards: NEVER send files, raw secrets, or internal notes.
- Delivery outcome states: sent, failed, and uncertain.
- Invariant: uncertain notifications must NEVER be automatically resent.
"""

from __future__ import annotations

import os
import re
import smtplib
import ssl
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import make_msgid
from enum import StrEnum
from typing import Literal

from sqlalchemy.orm import Session

from app.automation.models import Notification
from app.automation.repository import NotificationRepository


class NotificationKind(StrEnum):
    """Notification kinds supported by CIM automation (API contract)."""

    INCIDENT_REPORTED = "incident_reported"
    INCIDENT_ASSIGNED = "incident_assigned"
    P1_ALERT = "p1_alert"
    PUBLIC_STATE_UPDATED = "public_state_updated"
    PUBLIC_COMMENT_ADDED = "public_comment_added"
    INCIDENT_SUPPLEMENTED = "incident_supplemented"
    INFORMATION_REQUESTED = "information_requested"
    INFORMATION_REPLIED = "information_replied"
    RESOLUTION_FEEDBACK = "resolution_feedback"
    SLA_ESCALATED = "sla_escalated"


class NotificationDeliveryStatus(StrEnum):
    """Delivery statuses for notifications."""

    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    UNCERTAIN = "uncertain"


# Regex patterns for prohibited content in notification emails
PROHIBITED_SECRET_PATTERNS = [
    re.compile(r"\bpassword\s*[:=]\s*\S+", re.IGNORECASE),
    re.compile(r"password_hash", re.IGNORECASE),
    re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"access_token", re.IGNORECASE),
    re.compile(r"refresh_token", re.IGNORECASE),
    re.compile(r"client_secret", re.IGNORECASE),
    re.compile(r"WEBHOOK_HMAC_SECRET", re.IGNORECASE),
    re.compile(r"CIM_INTERNAL_SERVICE_BEARER_TOKENS", re.IGNORECASE),
    re.compile(r"N8N_ENCRYPTION_KEY", re.IGNORECASE),
    re.compile(r"argon2", re.IGNORECASE),
    re.compile(r"-----BEGIN\s+[A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(r"postgresql(?:\+psycopg)?://[^/\s:@]+:[^@\s]+@", re.IGNORECASE),
    re.compile(r"\bapi[_-]?key\s*[:=]", re.IGNORECASE),
]

PROHIBITED_FILE_PATTERNS = [
    re.compile(r"data:(?:image|application|text)/[a-zA-Z0-9\.\-]+;base64,", re.IGNORECASE),
    re.compile(r"base64,[A-Za-z0-9+/=]{20,}", re.IGNORECASE),
    re.compile(r"\battachment_id\b", re.IGNORECASE),
    re.compile(r"\battachments/\b", re.IGNORECASE),
    re.compile(r"\bdownload\?[^ \n\r\t]+token=", re.IGNORECASE),
]

PROHIBITED_INTERNAL_PATTERNS = [
    re.compile(r"\[internal\]", re.IGNORECASE),
    re.compile(r"ghi\s+chú\s+nội\s+bộ", re.IGNORECASE),
    re.compile(r"internal_note", re.IGNORECASE),
    re.compile(r"internal_comment", re.IGNORECASE),
    re.compile(r"visibility:\s*internal", re.IGNORECASE),
    re.compile(r"is_internal\s*[:=]\s*true", re.IGNORECASE),
    re.compile(r"handler_notes?", re.IGNORECASE),
    re.compile(r"triage_reason", re.IGNORECASE),
]

PROHIBITED_STAFF_LINK_FOR_REPORTER = re.compile(r"/staff/incidents/", re.IGNORECASE)


class NotificationSecurityError(ValueError):
    """Raised when an email payload contains prohibited sensitive content."""


@dataclass(frozen=True)
class NotificationEmail:
    """Safe email envelope ready for dispatch."""

    recipient_user_id: uuid.UUID
    recipient_email: str
    subject: str
    body_text: str
    link: str
    kind: NotificationKind
    incident_id: uuid.UUID
    body_html: str | None = None


def validate_notification_safety(email: NotificationEmail) -> None:
    """Enforce strict security policy on notification email content.

    Rules (docs/business-requirements.md & docs/api-contract.md):
    - NO CRLF header injection in recipient_email or subject.
    - NO raw secrets (passwords, session bearer tokens, API credentials, HMAC secrets).
    - NO file attachments, file binary payloads, base64 data, or signed file download URLs.
    - NO internal notes, staff-only comments, or triage internal notes.
    """
    if "\r" in email.recipient_email or "\n" in email.recipient_email:
        raise NotificationSecurityError(
            "Prohibited newline character detected in notification recipient_email"
        )
    if "\r" in email.subject or "\n" in email.subject:
        raise NotificationSecurityError(
            "Prohibited newline character detected in notification subject"
        )

    targets = [email.subject, email.body_text, email.link]
    if email.body_html:
        targets.append(email.body_html)

    combined_text = "\n".join(targets)

    # 1. Check for raw secrets
    for pattern in PROHIBITED_SECRET_PATTERNS:
        match = pattern.search(combined_text)
        if match:
            raise NotificationSecurityError(
                f"Prohibited secret pattern detected in notification email: '{match.group(0)}'"
            )

    # 2. Check for file attachments or raw binary data
    for pattern in PROHIBITED_FILE_PATTERNS:
        match = pattern.search(combined_text)
        if match:
            raise NotificationSecurityError(
                f"Prohibited file/binary pattern detected in notification email: '{match.group(0)}'"
            )

    # 3. Check for internal notes
    for pattern in PROHIBITED_INTERNAL_PATTERNS:
        match = pattern.search(combined_text)
        if match:
            raise NotificationSecurityError(
                f"Prohibited internal note detected in notification email: '{match.group(0)}'"
            )

    # 4. Check that reporter never receives staff portal links
    if email.kind in (
        NotificationKind.INCIDENT_REPORTED,
        NotificationKind.PUBLIC_STATE_UPDATED,
        NotificationKind.INFORMATION_REQUESTED,
    ):
        match = PROHIBITED_STAFF_LINK_FOR_REPORTER.search(combined_text)
        if match:
            raise NotificationSecurityError(
                f"Prohibited staff portal link detected in reporter email: '{match.group(0)}'"
            )


# ---------------------------------------------------------------------------
# Email Builders for the 3 MVP Scenarios (W6)
# ---------------------------------------------------------------------------


def build_reported_notification(
    incident_id: uuid.UUID,
    reporter_user_id: uuid.UUID,
    reporter_email: str,
    *,
    category: str | None = None,
    occurred_at: datetime | None = None,
    frontend_base_url: str = "http://localhost:5173",
) -> NotificationEmail:
    """Build confirmation email to reporter upon incident creation.

    Links to the public reporter view: /incidents/{incident_id}.
    Does NOT contain files, internal notes, or secrets.
    """
    short_id = str(incident_id)[:8]
    cat_label = category or "Sự cố cơ sở vật chất / an toàn"
    timestamp_str = (
        occurred_at.strftime("%Y-%m-%d %H:%M:%S UTC")
        if occurred_at
        else datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    )
    link = f"{frontend_base_url.rstrip('/')}/incidents/{incident_id}"

    subject = f"[CIM] Tiếp nhận báo cáo sự cố #{short_id}"
    body_text = (
        f"Xin chào,\n\n"
        f"Hệ thống Campus Incident Management đã tiếp nhận báo cáo của bạn:\n"
        f"- Mã sự cố: {incident_id}\n"
        f"- Danh mục: {cat_label}\n"
        f"- Thời gian ghi nhận: {timestamp_str}\n"
        f"- Trạng thái: Đang chờ xử lý\n\n"
        f"Bạn có thể theo dõi tiến độ xử lý và cập nhật bổ sung tại liên kết sau:\n"
        f"{link}\n\n"
        f"Trân trọng,\n"
        f"Đội ngũ hỗ trợ khuôn viên CIM"
    )

    email = NotificationEmail(
        recipient_user_id=reporter_user_id,
        recipient_email=reporter_email,
        subject=subject,
        body_text=body_text,
        link=link,
        kind=NotificationKind.INCIDENT_REPORTED,
        incident_id=incident_id,
    )
    validate_notification_safety(email)
    return email


def build_assigned_notification(
    incident_id: uuid.UUID,
    handler_user_id: uuid.UUID,
    handler_email: str,
    *,
    department_name: str | None = None,
    priority: str | None = None,
    frontend_base_url: str = "http://localhost:5173",
) -> NotificationEmail:
    """Build assignment notification to staff technician (handler).

    Links to the staff management portal: /staff/incidents/{incident_id}.
    Does NOT contain files, internal notes, or secrets.
    """
    short_id = str(incident_id)[:8]
    dept_label = department_name or "Bộ phận kỹ thuật"
    priority_label = priority or "P2"
    link = f"{frontend_base_url.rstrip('/')}/staff/incidents/{incident_id}"

    subject = f"[CIM] Phân công xử lý sự cố #{short_id}"
    body_text = (
        f"Kính gửi nhân viên kỹ thuật,\n\n"
        f"Bạn vừa được phân công xử lý sự cố mới:\n"
        f"- Mã sự cố: {incident_id}\n"
        f"- Bộ phận phụ trách: {dept_label}\n"
        f"- Mức ưu tiên: {priority_label}\n\n"
        f"Vui lòng truy cập hệ thống để tiếp nhận (Acknowledge) và thực hiện xử lý:\n"
        f"{link}\n\n"
        f"Hệ thống quản lý sự cố khuôn viên"
    )

    email = NotificationEmail(
        recipient_user_id=handler_user_id,
        recipient_email=handler_email,
        subject=subject,
        body_text=body_text,
        link=link,
        kind=NotificationKind.INCIDENT_ASSIGNED,
        incident_id=incident_id,
    )
    validate_notification_safety(email)
    return email


def build_p1_alert_notification(
    incident_id: uuid.UUID,
    manager_user_id: uuid.UUID,
    manager_email: str,
    *,
    reason: str | None = None,
    deadline: datetime | None = None,
    frontend_base_url: str = "http://localhost:5173",
) -> NotificationEmail:
    """Build urgent emergency alert notification for P1 incidents to department manager.

    Links to the staff triage/escalation view: /staff/incidents/{incident_id}.
    Does NOT contain files, internal notes, or secrets.
    """
    short_id = str(incident_id)[:8]
    reason_label = reason or "Sự cố có mức độ nghiêm trọng cao cần xử lý khẩn cấp"
    deadline_str = (
        deadline.strftime("%Y-%m-%d %H:%M:%S UTC")
        if deadline
        else "Trong vòng 30 phút kể từ khi báo cáo"
    )
    link = f"{frontend_base_url.rstrip('/')}/staff/incidents/{incident_id}"

    subject = f"[CIM KHẨN CẤP] Cảnh báo sự cố mức độ P1 #{short_id}"
    body_text = (
        f"CẢNH BÁO KHẨN CẤP (P1 CRITICAL ALERT)\n\n"
        f"Sự cố sau đây được phân loại mức ưu tiên P1:\n"
        f"- Mã sự cố: {incident_id}\n"
        f"- Lý do đánh giá: {reason_label}\n"
        f"- Hạn tiếp nhận SLA: {deadline_str}\n\n"
        f"Đề nghị ban quản lý và đội trực ca khẩn trương kiểm tra và điều phối nhân sự:\n"
        f"{link}\n\n"
        f"Ban quản lý an toàn & vận hành khuôn viên"
    )

    email = NotificationEmail(
        recipient_user_id=manager_user_id,
        recipient_email=manager_email,
        subject=subject,
        body_text=body_text,
        link=link,
        kind=NotificationKind.P1_ALERT,
        incident_id=incident_id,
    )
    validate_notification_safety(email)
    return email


# ---------------------------------------------------------------------------
# Email Builders for Public State Updates (W9)
# ---------------------------------------------------------------------------

VALID_PUBLIC_STATES = {
    "reported": "Đã tiếp nhận báo cáo",
    "assigned": "Đã phân công nhân viên phụ trách",
    "in_progress": "Đang trong quá trình xử lý",
    "resolved": "Đã được xử lý / khắc phục",
    "closed": "Đã đóng sự cố",
    "reopened": "Đã được mở lại để kiểm tra tiếp",
}


def build_public_state_notification(
    incident_id: uuid.UUID,
    reporter_user_id: uuid.UUID,
    reporter_email: str,
    new_state: str,
    *,
    resolution_summary: str | None = None,
    updated_at: datetime | None = None,
    frontend_base_url: str = "http://localhost:5173",
) -> NotificationEmail:
    """Build public state update notification exclusively for the incident reporter (W9).

    Guarantees:
    - Reporter only receives updates for valid public states:
      assigned, in_progress, resolved, closed, reopened.
    - Contains ONLY public information: public status, resolution summary, public link.
    - Strictly forbids internal staff notes, technician secrets, or /staff/* portal links.
    - Protected by idempotency key (event_id, 'public_state_updated', reporter_user_id).
    """
    clean_state = new_state.lower().strip()
    if clean_state not in VALID_PUBLIC_STATES:
        allowed = list(VALID_PUBLIC_STATES.keys())
        raise ValueError(f"Invalid public state: '{new_state}'. Allowed public states: {allowed}")

    short_id = str(incident_id)[:8]
    state_display = VALID_PUBLIC_STATES[clean_state]
    timestamp_str = (
        updated_at.strftime("%Y-%m-%d %H:%M:%S UTC")
        if updated_at
        else datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    )
    link = f"{frontend_base_url.rstrip('/')}/incidents/{incident_id}"

    subject = f"[CIM] Cập nhật tiến độ sự cố #{short_id}: {state_display}"

    resolution_section = ""
    if resolution_summary:
        sanitized_summary = resolution_summary.strip()[:500]
        resolution_section = f"\n- Kết quả xử lý công khai: {sanitized_summary}\n"

    body_text = (
        f"Xin chào,\n\n"
        f"Sự cố của bạn (Mã: {incident_id}) vừa có cập nhật trạng thái mới:\n"
        f"- Trạng thái mới: {state_display}\n"
        f"- Thời gian cập nhật: {timestamp_str}\n"
        f"{resolution_section}\n"
        f"Bạn có thể theo dõi tiến độ chi tiết hoặc bổ sung ý kiến tại liên kết công khai:\n"
        f"{link}\n\n"
        f"Trân trọng,\n"
        f"Đội ngũ hỗ trợ khuôn viên CIM"
    )

    email = NotificationEmail(
        recipient_user_id=reporter_user_id,
        recipient_email=reporter_email,
        subject=subject,
        body_text=body_text,
        link=link,
        kind=NotificationKind.PUBLIC_STATE_UPDATED,
        incident_id=incident_id,
    )
    validate_notification_safety(email)
    return email


# ---------------------------------------------------------------------------
# Email Builders for New NC9/NC10 Activity Events
# ---------------------------------------------------------------------------


def build_public_comment_notification(
    incident_id: uuid.UUID,
    recipient_user_id: uuid.UUID,
    recipient_email: str,
    *,
    recipient_portal: Literal["reporter", "staff"] = "reporter",
    occurred_at: datetime | None = None,
    frontend_base_url: str = "http://localhost:5173",
) -> NotificationEmail:
    """Build privacy-safe email for a new public comment (no raw comment text or files)."""
    short_id = str(incident_id)[:8]
    timestamp_str = (
        occurred_at.strftime("%Y-%m-%d %H:%M:%S UTC")
        if occurred_at
        else datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    )
    path_prefix = "/incidents" if recipient_portal == "reporter" else "/staff/incidents"
    link = f"{frontend_base_url.rstrip('/')}{path_prefix}/{incident_id}"

    subject = f"[CIM] Phản hồi công khai mới cho sự cố #{short_id}"
    body_text = (
        f"Xin chào,\n\n"
        f"Sự cố #{short_id} (Mã: {incident_id}) vừa có phản hồi công khai mới:\n"
        f"- Thời gian ghi nhận: {timestamp_str}\n\n"
        f"Vui lòng đăng nhập hệ thống để xem chi tiết tại liên kết sau:\n"
        f"{link}\n\n"
        f"Trân trọng,\n"
        f"Hệ thống quản lý sự cố khuôn viên CIM"
    )

    email = NotificationEmail(
        recipient_user_id=recipient_user_id,
        recipient_email=recipient_email,
        subject=subject,
        body_text=body_text,
        link=link,
        kind=NotificationKind.PUBLIC_COMMENT_ADDED,
        incident_id=incident_id,
    )
    validate_notification_safety(email)
    return email


def build_supplemented_notification(
    incident_id: uuid.UUID,
    staff_user_id: uuid.UUID,
    staff_email: str,
    *,
    occurred_at: datetime | None = None,
    frontend_base_url: str = "http://localhost:5173",
) -> NotificationEmail:
    """Build privacy-safe email notifying assigned staff of a reporter supplement."""
    short_id = str(incident_id)[:8]
    timestamp_str = (
        occurred_at.strftime("%Y-%m-%d %H:%M:%S UTC")
        if occurred_at
        else datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    )
    link = f"{frontend_base_url.rstrip('/')}/staff/incidents/{incident_id}"

    subject = f"[CIM] Bổ sung thông tin mới cho sự cố #{short_id}"
    body_text = (
        f"Kính gửi cán bộ xử lý,\n\n"
        f"Người báo cáo vừa bổ sung thông tin mới cho sự cố #{short_id} (Mã: {incident_id}):\n"
        f"- Thời gian ghi nhận: {timestamp_str}\n\n"
        f"Vui lòng truy cập cổng xử lý để xem chi tiết cập nhật:\n"
        f"{link}\n\n"
        f"Hệ thống quản lý sự cố khuôn viên CIM"
    )

    email = NotificationEmail(
        recipient_user_id=staff_user_id,
        recipient_email=staff_email,
        subject=subject,
        body_text=body_text,
        link=link,
        kind=NotificationKind.INCIDENT_SUPPLEMENTED,
        incident_id=incident_id,
    )
    validate_notification_safety(email)
    return email


def build_information_requested_notification(
    incident_id: uuid.UUID,
    reporter_user_id: uuid.UUID,
    reporter_email: str,
    *,
    occurred_at: datetime | None = None,
    frontend_base_url: str = "http://localhost:5173",
) -> NotificationEmail:
    """Build privacy-safe email notifying reporter of a staff information request."""
    short_id = str(incident_id)[:8]
    timestamp_str = (
        occurred_at.strftime("%Y-%m-%d %H:%M:%S UTC")
        if occurred_at
        else datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    )
    link = f"{frontend_base_url.rstrip('/')}/incidents/{incident_id}"

    subject = f"[CIM] Yêu cầu bổ sung thông tin cho sự cố #{short_id}"
    body_text = (
        f"Xin chào,\n\n"
        f"Bộ phận xử lý vừa gửi yêu cầu bổ sung thông tin cho sự cố #{short_id} "
        f"(Mã: {incident_id}):\n"
        f"- Thời gian yêu cầu: {timestamp_str}\n\n"
        f"Vui lòng mở báo cáo để xem và phản hồi yêu cầu tại liên kết công khai:\n"
        f"{link}\n\n"
        f"Trân trọng,\n"
        f"Đội ngũ hỗ trợ khuôn viên CIM"
    )

    email = NotificationEmail(
        recipient_user_id=reporter_user_id,
        recipient_email=reporter_email,
        subject=subject,
        body_text=body_text,
        link=link,
        kind=NotificationKind.INFORMATION_REQUESTED,
        incident_id=incident_id,
    )
    validate_notification_safety(email)
    return email


def build_information_replied_notification(
    incident_id: uuid.UUID,
    staff_user_id: uuid.UUID,
    staff_email: str,
    *,
    occurred_at: datetime | None = None,
    frontend_base_url: str = "http://localhost:5173",
) -> NotificationEmail:
    """Build privacy-safe email notifying staff that reporter replied to an info request."""
    short_id = str(incident_id)[:8]
    timestamp_str = (
        occurred_at.strftime("%Y-%m-%d %H:%M:%S UTC")
        if occurred_at
        else datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    )
    link = f"{frontend_base_url.rstrip('/')}/staff/incidents/{incident_id}"

    subject = f"[CIM] Người báo đã trả lời yêu cầu bổ sung #{short_id}"
    body_text = (
        f"Kính gửi cán bộ xử lý,\n\n"
        f"Người báo cáo đã phản hồi yêu cầu bổ sung thông tin cho sự cố #{short_id} "
        f"(Mã: {incident_id}):\n"
        f"- Thời gian phản hồi: {timestamp_str}\n\n"
        f"Vui lòng mở hồ sơ để xem nội dung bổ sung:\n"
        f"{link}\n\n"
        f"Hệ thống quản lý sự cố khuôn viên CIM"
    )

    email = NotificationEmail(
        recipient_user_id=staff_user_id,
        recipient_email=staff_email,
        subject=subject,
        body_text=body_text,
        link=link,
        kind=NotificationKind.INFORMATION_REPLIED,
        incident_id=incident_id,
    )
    validate_notification_safety(email)
    return email


def build_resolution_feedback_notification(
    incident_id: uuid.UUID,
    staff_user_id: uuid.UUID,
    staff_email: str,
    *,
    occurred_at: datetime | None = None,
    frontend_base_url: str = "http://localhost:5173",
) -> NotificationEmail:
    """Build privacy-safe email notifying staff of reporter resolution feedback."""
    short_id = str(incident_id)[:8]
    timestamp_str = (
        occurred_at.strftime("%Y-%m-%d %H:%M:%S UTC")
        if occurred_at
        else datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    )
    link = f"{frontend_base_url.rstrip('/')}/staff/incidents/{incident_id}"

    subject = f"[CIM] Phản hồi kết quả xử lý sự cố #{short_id}"
    body_text = (
        f"Kính gửi cán bộ xử lý,\n\n"
        f"Người báo cáo vừa gửi phản hồi về kết quả xử lý sự cố #{short_id} "
        f"(Mã: {incident_id}):\n"
        f"- Thời gian ghi nhận: {timestamp_str}\n\n"
        f"Vui lòng mở hồ sơ để xem chi tiết phản hồi:\n"
        f"{link}\n\n"
        f"Hệ thống quản lý sự cố khuôn viên CIM"
    )

    email = NotificationEmail(
        recipient_user_id=staff_user_id,
        recipient_email=staff_email,
        subject=subject,
        body_text=body_text,
        link=link,
        kind=NotificationKind.RESOLUTION_FEEDBACK,
        incident_id=incident_id,
    )
    validate_notification_safety(email)
    return email


def build_sla_escalated_notification(
    incident_id: uuid.UUID,
    recipient_user_id: uuid.UUID,
    recipient_email: str,
    *,
    department_name: str | None = None,
    priority: str | None = None,
    deadline: datetime | None = None,
    frontend_base_url: str = "http://localhost:5173",
) -> NotificationEmail:
    """Build SLA escalation alert email for department managers and assigned handlers."""
    short_id = str(incident_id)[:8]
    dept_label = department_name or "Bộ phận phụ trách"
    priority_label = (priority or "REVIEW").upper()
    deadline_str = (
        deadline.strftime("%Y-%m-%d %H:%M:%S UTC") if deadline else "Đã quá hạn tiếp nhận"
    )
    link = f"{frontend_base_url.rstrip('/')}/staff/incidents/{incident_id}"

    subject = f"[CIM SLA] Cảnh báo quá hạn tiếp nhận sự cố #{short_id}"
    body_text = (
        f"CẢNH BÁO QUÁ HẠN SLA TIẾP NHẬN\n\n"
        f"Sự cố sau đây đã vượt quá hạn tiếp nhận và vừa được nâng cấp cảnh báo:\n"
        f"- Mã sự cố: {incident_id}\n"
        f"- Bộ phận phụ trách: {dept_label}\n"
        f"- Mức ưu tiên: {priority_label}\n"
        f"- Hạn tiếp nhận SLA: {deadline_str}\n\n"
        f"Vui lòng mở cổng xử lý để tiếp nhận hoặc điều phối ngay:\n"
        f"{link}\n\n"
        f"Hệ thống quản lý sự cố khuôn viên CIM"
    )

    email = NotificationEmail(
        recipient_user_id=recipient_user_id,
        recipient_email=recipient_email,
        subject=subject,
        body_text=body_text,
        link=link,
        kind=NotificationKind.SLA_ESCALATED,
        incident_id=incident_id,
    )
    validate_notification_safety(email)
    return email


def resolve_lifecycle_notification_emails(
    db: Session,
    *,
    event_type: str,
    incident: object,
    occurred_at: datetime | None = None,
    frontend_base_url: str = "http://localhost:5173",
) -> list[NotificationEmail]:
    """Resolve safe email notifications for core lifecycle events.

    Covers:
    - incident.reported -> reporter confirmation + P1 alert to active department managers.
    - incident.assigned -> assigned handler (or active department managers if unassigned).
    - incident.priority_changed -> P1 alert to active department managers & handler when P1.
    - sla.escalated -> SLA alert to active department managers & assigned handler.
    """
    import sqlalchemy as sa

    from app.models import Department, User

    def _active_user(user_id: uuid.UUID | None) -> User | None:
        if user_id is None:
            return None
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            return None
        return user

    def _active_managers(department_id: uuid.UUID | None) -> list[User]:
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

    incident_id: uuid.UUID = incident.id  # type: ignore[attr-defined]
    department_id: uuid.UUID | None = getattr(incident, "department_id", None)
    dept_name: str | None = None
    if department_id is not None:
        dept = db.get(Department, department_id)
        if dept is not None:
            dept_name = dept.name

    reporter = _active_user(getattr(incident, "reporter_id", None))
    handler = _active_user(getattr(incident, "assigned_handler_id", None))
    managers = _active_managers(department_id)
    priority: str | None = getattr(incident, "priority", None)
    triage_required = bool(getattr(incident, "triage_required", False))
    deadline: datetime | None = getattr(incident, "acknowledgment_deadline_at", None)
    category_label: str | None = getattr(incident, "category_label", None) or getattr(
        incident, "category", None
    )
    rule_eval = getattr(incident, "rule_evaluation", None) or {}
    reason: str | None = rule_eval.get("reason") if isinstance(rule_eval, dict) else None

    emails: list[NotificationEmail] = []
    seen_keys: set[tuple[uuid.UUID, NotificationKind]] = set()

    def _add(email_obj: NotificationEmail) -> None:
        key = (email_obj.recipient_user_id, email_obj.kind)
        if key in seen_keys:
            return
        seen_keys.add(key)
        emails.append(email_obj)

    if event_type == "incident.reported":
        if reporter is not None:
            _add(
                build_reported_notification(
                    incident_id=incident_id,
                    reporter_user_id=reporter.id,
                    reporter_email=reporter.email,
                    category=category_label,
                    occurred_at=occurred_at,
                    frontend_base_url=frontend_base_url,
                )
            )
        if priority == "p1" and not triage_required:
            for mgr in managers:
                _add(
                    build_p1_alert_notification(
                        incident_id=incident_id,
                        manager_user_id=mgr.id,
                        manager_email=mgr.email,
                        reason=reason,
                        deadline=deadline,
                        frontend_base_url=frontend_base_url,
                    )
                )
    elif event_type == "incident.assigned":
        targets = [handler] if handler is not None else managers
        for recipient in targets:
            _add(
                build_assigned_notification(
                    incident_id=incident_id,
                    handler_user_id=recipient.id,
                    handler_email=recipient.email,
                    department_name=dept_name,
                    priority=priority.upper() if priority else None,
                    frontend_base_url=frontend_base_url,
                )
            )
    elif event_type == "incident.priority_changed":
        if priority == "p1":
            for mgr in managers:
                _add(
                    build_p1_alert_notification(
                        incident_id=incident_id,
                        manager_user_id=mgr.id,
                        manager_email=mgr.email,
                        reason=reason or "Sự cố vừa được điều chỉnh lên mức ưu tiên P1",
                        deadline=deadline,
                        frontend_base_url=frontend_base_url,
                    )
                )
            if handler is not None:
                _add(
                    build_p1_alert_notification(
                        incident_id=incident_id,
                        manager_user_id=handler.id,
                        manager_email=handler.email,
                        reason=reason or "Sự cố vừa được điều chỉnh lên mức ưu tiên P1",
                        deadline=deadline,
                        frontend_base_url=frontend_base_url,
                    )
                )
    elif event_type == "sla.escalated":
        for recipient in [*managers, *([handler] if handler is not None else [])]:
            _add(
                build_sla_escalated_notification(
                    incident_id=incident_id,
                    recipient_user_id=recipient.id,
                    recipient_email=recipient.email,
                    department_name=dept_name,
                    priority=priority,
                    deadline=deadline,
                    frontend_base_url=frontend_base_url,
                )
            )

    return emails


def resolve_activity_notification_emails(
    db: Session,
    *,
    event_type: str,
    incident: object,
    occurred_at: datetime | None = None,
    metadata: dict[str, object] | None = None,
    frontend_base_url: str = "http://localhost:5173",
) -> list[NotificationEmail]:
    """Resolve safe email notifications for new NC9/NC10 incident activity events.

    Policy guarantees:
    - Never emails the triggering actor (``actor_id`` in metadata).
    - Internal comments (``visibility == 'internal'``) NEVER email the reporter.
    - Deduplicates recipients by ``user.id`` and skips inactive users.
    - All generated emails pass ``validate_notification_safety()``.
    """
    import sqlalchemy as sa

    from app.models import User

    extra = metadata or {}
    actor_id = str(extra.get("actor_id")) if extra.get("actor_id") is not None else None

    def _active_user(user_id: uuid.UUID | None) -> User | None:
        if user_id is None:
            return None
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            return None
        return user

    def _active_managers(department_id: uuid.UUID | None) -> list[User]:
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

    incident_id: uuid.UUID = incident.id  # type: ignore[attr-defined]
    reporter = _active_user(getattr(incident, "reporter_id", None))
    handler = _active_user(getattr(incident, "assigned_handler_id", None))
    managers = _active_managers(getattr(incident, "department_id", None))
    staff_targets = [handler] if handler is not None else managers

    emails: list[NotificationEmail] = []
    seen_users: set[uuid.UUID] = set()

    def _add(email_obj: NotificationEmail) -> None:
        if actor_id and str(email_obj.recipient_user_id) == actor_id:
            return
        if email_obj.recipient_user_id in seen_users:
            return
        seen_users.add(email_obj.recipient_user_id)
        emails.append(email_obj)

    if event_type == "incident.information_requested":
        if reporter is not None:
            _add(
                build_information_requested_notification(
                    incident_id=incident_id,
                    reporter_user_id=reporter.id,
                    reporter_email=reporter.email,
                    occurred_at=occurred_at,
                    frontend_base_url=frontend_base_url,
                )
            )
    elif event_type == "incident.information_replied":
        for recipient in staff_targets:
            _add(
                build_information_replied_notification(
                    incident_id=incident_id,
                    staff_user_id=recipient.id,
                    staff_email=recipient.email,
                    occurred_at=occurred_at,
                    frontend_base_url=frontend_base_url,
                )
            )
    elif event_type == "incident.resolution_feedback":
        for recipient in staff_targets:
            _add(
                build_resolution_feedback_notification(
                    incident_id=incident_id,
                    staff_user_id=recipient.id,
                    staff_email=recipient.email,
                    occurred_at=occurred_at,
                    frontend_base_url=frontend_base_url,
                )
            )
    elif event_type == "incident.supplemented":
        for recipient in staff_targets:
            _add(
                build_supplemented_notification(
                    incident_id=incident_id,
                    staff_user_id=recipient.id,
                    staff_email=recipient.email,
                    occurred_at=occurred_at,
                    frontend_base_url=frontend_base_url,
                )
            )
    elif event_type == "incident.commented":
        visibility = str(extra.get("visibility", "public")).lower().strip()
        author_role = str(extra.get("author_role", "reporter")).lower().strip()
        if visibility == "internal":
            # Internal notes are strictly excluded from outbound email notifications.
            return []
        if author_role == "reporter":
            for recipient in staff_targets:
                _add(
                    build_public_comment_notification(
                        incident_id=incident_id,
                        recipient_user_id=recipient.id,
                        recipient_email=recipient.email,
                        recipient_portal="staff",
                        occurred_at=occurred_at,
                        frontend_base_url=frontend_base_url,
                    )
                )
        elif reporter is not None:
            _add(
                build_public_comment_notification(
                    incident_id=incident_id,
                    recipient_user_id=reporter.id,
                    recipient_email=reporter.email,
                    recipient_portal="reporter",
                    occurred_at=occurred_at,
                    frontend_base_url=frontend_base_url,
                )
            )

    return emails


# ---------------------------------------------------------------------------
# Test Email Sender & Dispatching Engine
# ---------------------------------------------------------------------------


@dataclass
class EmailDispatchResult:
    """Result of an email sending attempt."""

    status: Literal["sent", "failed", "uncertain"]
    provider_message_id: str | None = None
    error_message: str | None = None


class DemoEmailSender:
    """In-memory demo email sender simulating SMTP / mail provider.

    Captures sent emails for verification and supports simulated failure
    and uncertain network states.
    """

    def __init__(self) -> None:
        self.sent_emails: list[NotificationEmail] = []
        self._next_outcome: Literal["sent", "failed", "uncertain"] | None = None
        self._next_error: str | None = None

    def set_next_outcome(
        self,
        outcome: Literal["sent", "failed", "uncertain"],
        error_message: str | None = None,
    ) -> None:
        """Force the outcome of the subsequent send call (used for testing)."""
        self._next_outcome = outcome
        self._next_error = error_message

    def send(self, email: NotificationEmail) -> EmailDispatchResult:
        """Deliver the email to the test mailbox or simulate failure."""
        validate_notification_safety(email)

        outcome = self._next_outcome or "sent"
        error_msg = self._next_error
        self._next_outcome = None
        self._next_error = None

        if outcome == "sent":
            self.sent_emails.append(email)
            msg_id = f"demo-msg-{uuid.uuid4().hex[:12]}"
            return EmailDispatchResult(status="sent", provider_message_id=msg_id)

        if outcome == "failed":
            return EmailDispatchResult(
                status="failed",
                error_message=error_msg or "Mail server rejected recipient: 550 User not found",
            )

        # outcome == "uncertain"
        # Network timeout / dropped connection midway
        return EmailDispatchResult(
            status="uncertain",
            error_message=(
                error_msg
                or "Connection timed out during SMTP DATA stream; delivery state is uncertain"
            ),
        )

    def clear(self) -> None:
        self.sent_emails.clear()
        self._next_outcome = None
        self._next_error = None


# Singleton test sender for automation workflows
demo_email_sender = DemoEmailSender()


class SmtpTestEmailSender:
    """SMTP delivery with optional TLS and relay authentication."""

    def send(self, email: NotificationEmail) -> EmailDispatchResult:
        validate_notification_safety(email)
        message = EmailMessage()
        message["From"] = os.getenv("CIM_SMTP_FROM", "notifications@demo.invalid")
        message["To"] = email.recipient_email
        message["Subject"] = email.subject
        message["Message-ID"] = make_msgid(domain=str(message["From"].addresses[0].domain))
        message.set_content(email.body_text)
        timeout_seconds = float(os.getenv("CIM_SMTP_TIMEOUT_SECONDS", "10"))
        tls_mode = os.getenv("CIM_SMTP_TLS", "none")
        user = os.getenv("CIM_SMTP_USER")
        password = os.getenv("CIM_SMTP_PASSWORD")
        if tls_mode not in {"none", "starttls", "implicit"} or (
            user and (not password or tls_mode == "none")
        ):
            return EmailDispatchResult(status="failed", error_message="Invalid SMTP configuration")
        host = os.environ["CIM_SMTP_HOST"]
        port = int(os.getenv("CIM_SMTP_PORT", "1025"))
        context = ssl.create_default_context() if tls_mode != "none" else None
        try:
            smtp = (
                smtplib.SMTP_SSL(host, port, timeout=timeout_seconds, context=context)
                if tls_mode == "implicit"
                else smtplib.SMTP(host, port, timeout=timeout_seconds)
            )
        except OSError, smtplib.SMTPException:
            return EmailDispatchResult(
                status="failed", error_message="SMTP relay unavailable before sending"
            )
        try:
            with smtp:
                try:
                    if tls_mode == "starttls":
                        smtp.starttls(context=context)
                    if user and password:
                        smtp.login(user, password)
                except OSError, smtplib.SMTPException:
                    return EmailDispatchResult(
                        status="failed", error_message="SMTP setup failed before sending"
                    )
                smtp.send_message(message)
            return EmailDispatchResult(
                status="sent", provider_message_id=str(message["Message-ID"])
            )
        except OSError, smtplib.SMTPException:
            return EmailDispatchResult(
                status="uncertain", error_message="SMTP delivery outcome unknown"
            )


def dispatch_notification_task(
    db: Session,
    event_id: uuid.UUID,
    email: NotificationEmail,
    sender: DemoEmailSender | None = None,
) -> tuple[Notification, EmailDispatchResult, bool]:
    """Execute complete notification claim and dispatch workflow atomically.

    Steps:
    1. Claim notification task via (event_id, kind, recipient_user_id).
    2. If already claimed (should_send == False): return immediately without sending.
    3. If should_send == True: deliver email via sender.
    4. Record final outcome (sent, failed, or uncertain) via complete_notification.
    5. Returns (notification, result, was_newly_sent).

    Under NO circumstances will an 'uncertain' or 'sent' notification be automatically resent.
    """
    repo = NotificationRepository(db)
    notification, should_send = repo.claim_notification(
        event_id=event_id,
        kind=email.kind.value if isinstance(email.kind, NotificationKind) else str(email.kind),
        recipient_user_id=email.recipient_user_id,
    )

    if not should_send:
        # Already claimed - return existing record without dispatch
        existing_result = EmailDispatchResult(
            status=notification.status,  # type: ignore[arg-type]
            provider_message_id=notification.provider_message_id,
            error_message=notification.error_message,
        )
        return notification, existing_result, False

    # Persist the unique claim before the network send. A crash leaves a pending
    # claim for operator review, and replay cannot resend it.
    db.commit()
    active_sender = sender or (
        SmtpTestEmailSender() if os.getenv("CIM_SMTP_HOST") else demo_email_sender
    )
    try:
        dispatch_result = active_sender.send(email)
    except Exception as exc:  # noqa: BLE001
        dispatch_result = EmailDispatchResult(
            status="uncertain",
            error_message=f"Unexpected exception during dispatch: {exc}",
        )

    completed_record = repo.complete_notification(
        notification_id=notification.id,
        status=dispatch_result.status,
        provider_message_id=dispatch_result.provider_message_id,
        error_message=dispatch_result.error_message,
    )
    assert completed_record is not None
    return completed_record, dispatch_result, True
