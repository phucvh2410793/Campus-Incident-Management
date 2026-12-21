import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator


class EventType(StrEnum):
    """Event types supported by CIM event envelope (docs/api-contract.md section 6)."""

    INCIDENT_STATE_CHANGED = "incident.state_changed"
    INCIDENT_REPORTED = "incident.reported"
    INCIDENT_ASSIGNED = "incident.assigned"
    INCIDENT_PRIORITY_CHANGED = "incident.priority_changed"
    INCIDENT_COMMENTED = "incident.commented"
    INCIDENT_SUPPLEMENTED = "incident.supplemented"
    INFORMATION_REQUESTED = "incident.information_requested"
    INFORMATION_REPLIED = "incident.information_replied"
    RESOLUTION_FEEDBACK = "incident.resolution_feedback"
    LOCATION_CORRECTED = "incident.location_corrected"
    SLA_ESCALATED = "sla.escalated"


class InboxNotificationKind(StrEnum):
    """Notification kinds surfaced in the personal web inbox (N5-NC9)."""

    INCIDENT_REPORTED = "incident_reported"
    INCIDENT_ASSIGNED = "incident_assigned"
    P1_ALERT = "p1_alert"
    PUBLIC_STATE_UPDATED = "public_state_updated"
    PRIORITY_CHANGED = "priority_changed"
    SLA_ESCALATED = "sla_escalated"
    TRIAGE_REQUIRED = "triage_required"
    PUBLIC_COMMENT_ADDED = "public_comment_added"
    INTERNAL_NOTE_ADDED = "internal_note_added"
    INCIDENT_SUPPLEMENTED = "incident_supplemented"
    INFORMATION_REQUESTED = "information_requested"
    INFORMATION_REPLIED = "information_replied"
    RESOLUTION_FEEDBACK = "resolution_feedback"
    LOCATION_CORRECTED = "location_corrected"


class EventEnvelope(BaseModel):
    """Strict Event Envelope schema for dispatcher <-> n8n webhook communication.

    Contract rules:
    - Extra fields are strictly forbidden to ensure sensitive data (evidence, descriptions,
      internal comments, raw secrets) cannot leak into event payloads.
    - Timestamps are formatted as ISO 8601 UTC with trailing 'Z'.
    - event_id, incident_id, and request_id must be valid UUIDs.
    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        populate_by_name=True,
    )

    public_state: Literal["assigned", "in_progress", "resolved", "closed"] | None = Field(
        default=None, exclude=True
    )

    event_id: uuid.UUID = Field(
        default_factory=uuid.uuid4,
        description="Unique event ID serving as idempotency key.",
    )
    event_type: EventType = Field(
        description="Domain event type.",
    )
    incident_id: uuid.UUID = Field(
        description="ID of the related incident.",
    )
    occurred_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        description="Event creation timestamp in UTC.",
    )
    schema_version: int = Field(
        default=1,
        ge=1,
        description="Schema version of this event contract.",
    )
    request_id: uuid.UUID = Field(
        default_factory=uuid.uuid4,
        description="Correlation request ID matching X-Request-ID.",
    )

    @field_validator("occurred_at")
    @classmethod
    def ensure_utc(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            return v.replace(tzinfo=UTC)
        return v.astimezone(UTC)

    @field_serializer("occurred_at")
    def serialize_datetime(self, dt: datetime) -> str:
        # Standardize to format 2026-11-02T09:30:00Z
        return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    @field_serializer("event_id", "incident_id", "request_id")
    def serialize_uuid(self, u: uuid.UUID) -> str:
        return str(u)


def _ensure_utc(v: datetime | None) -> datetime | None:
    if v is None:
        return None
    if v.tzinfo is None:
        return v.replace(tzinfo=UTC)
    return v.astimezone(UTC)


def _format_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class InboxNotificationDTO(BaseModel):
    """Canonical personal web inbox notification DTO (N5-NC9).

    Strictly excludes raw incident descriptions, answers, evidence/attachments,
    internal notes, secrets, and email delivery metadata.
    """

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: uuid.UUID
    event_id: uuid.UUID
    event_type: str
    kind: InboxNotificationKind
    incident_id: uuid.UUID
    recipient_user_id: uuid.UUID
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=500)
    deep_link: str = Field(pattern=r"^/(?:staff/)?incidents/[0-9a-fA-F-]{36}$")
    is_read: bool
    read_at: datetime | None = None
    occurred_at: datetime
    created_at: datetime

    @field_validator("occurred_at", "created_at", "read_at")
    @classmethod
    def normalize_timestamps(cls, v: datetime | None) -> datetime | None:
        return _ensure_utc(v)

    @field_serializer("occurred_at", "created_at", "read_at")
    def serialize_timestamps(self, dt: datetime | None) -> str | None:
        return _format_utc(dt)


class InboxListResponse(BaseModel):
    """Paginated personal inbox response."""

    model_config = ConfigDict(extra="forbid")

    items: list[InboxNotificationDTO]
    next_cursor: str | None = None
    unread_count: int = Field(ge=0)


class InboxUnreadCountResponse(BaseModel):
    """Unread counter response for personal inbox."""

    model_config = ConfigDict(extra="forbid")

    unread_count: int = Field(ge=0)


class InboxMarkReadResponse(BaseModel):
    """Response when marking a single inbox notification as read."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    is_read: bool
    read_at: datetime

    @field_validator("read_at")
    @classmethod
    def normalize_read_at(cls, v: datetime) -> datetime:
        normalized = _ensure_utc(v)
        assert normalized is not None
        return normalized

    @field_serializer("read_at")
    def serialize_read_at(self, dt: datetime) -> str:
        formatted = _format_utc(dt)
        assert formatted is not None
        return formatted


class InboxMarkAllReadResponse(BaseModel):
    """Response when marking all unread inbox notifications as read."""

    model_config = ConfigDict(extra="forbid")

    updated_count: int = Field(ge=0)
    unread_count: int = Field(ge=0)


class InboxOpenLinkResponse(BaseModel):
    """Permission-checked deep-link resolution response."""

    model_config = ConfigDict(extra="forbid")

    notification_id: uuid.UUID
    incident_id: uuid.UUID
    deep_link: str = Field(pattern=r"^/(?:staff/)?incidents/[0-9a-fA-F-]{36}$")
    can_access: bool


class InboxEventMappingRule(BaseModel):
    """Fixture-backed rule mapping a domain event type to inbox recipient/kind/link."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_type: EventType
    kind: InboxNotificationKind
    target_role: Literal[
        "reporter",
        "assigned_handler",
        "department_manager",
        "triage_manager",
    ]
    portal: Literal["reporter", "staff"]
    deep_link_template: str
    condition: str | None = None
