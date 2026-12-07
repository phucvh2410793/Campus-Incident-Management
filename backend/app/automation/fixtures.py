import uuid
from datetime import UTC, datetime
from typing import Any

from app.automation.inbox import EVENT_INBOX_MAPPING_RULES, build_inbox_notification_payload
from app.automation.schemas import (
    EventEnvelope,
    EventType,
    InboxEventMappingRule,
    InboxNotificationDTO,
    InboxNotificationKind,
)

SAMPLE_WEBHOOK_SECRET = "test-webhook-hmac-secret-k39x9v1z"

# Deterministic UUIDs for reproducibility across tests and documentation
SAMPLE_INCIDENT_ID = uuid.UUID("2ee24992-34d3-4955-9e5c-f7446fd42393")
SAMPLE_EVENT_REPORTED_ID = uuid.UUID("d69996e8-ae76-44d4-a396-41694498feb3")
SAMPLE_EVENT_ASSIGNED_ID = uuid.UUID("a1112222-3333-4444-5555-666677778888")
SAMPLE_EVENT_PRIORITY_ID = uuid.UUID("b2223333-4444-5555-6666-777788889999")
SAMPLE_EVENT_ESCALATED_ID = uuid.UUID("c3334444-5555-6666-7777-888899990000")
SAMPLE_EVENT_STATE_CHANGED_ID = uuid.UUID("d4445555-6666-4777-8888-999900001111")
SAMPLE_EVENT_COMMENTED_ID = uuid.UUID("e5556666-7777-4888-9999-000011112222")
SAMPLE_EVENT_SUPPLEMENTED_ID = uuid.UUID("f6667777-8888-4999-aaaa-111122223333")
SAMPLE_REQUEST_ID = uuid.UUID("9c23fa93-756a-45c7-805b-96d9094b908d")

# Deterministic recipient UUIDs matching backend/app/auth/seed_demo.py
SAMPLE_REPORTER_USER_ID = uuid.UUID("10000000-0000-4000-8000-000000000001")
SAMPLE_HANDLER_USER_ID = uuid.UUID("10000000-0000-4000-8000-000000000002")
SAMPLE_MANAGER_USER_ID = uuid.UUID("10000000-0000-4000-8000-000000000003")
SAMPLE_ADMIN_USER_ID = uuid.UUID("10000000-0000-4000-8000-000000000004")
SAMPLE_TRIAGE_MANAGER_USER_ID = uuid.UUID("10000000-0000-4000-8000-000000000005")

SAMPLE_TIMESTAMP_UTC = datetime(2026, 11, 2, 9, 30, 0, tzinfo=UTC)


def get_fixture_reported_event() -> EventEnvelope:
    """Standard fixture for incident.reported matching docs/api-contract.md section 6."""
    return EventEnvelope(
        event_id=SAMPLE_EVENT_REPORTED_ID,
        event_type=EventType.INCIDENT_REPORTED,
        incident_id=SAMPLE_INCIDENT_ID,
        occurred_at=SAMPLE_TIMESTAMP_UTC,
        schema_version=1,
        request_id=SAMPLE_REQUEST_ID,
    )


def get_fixture_assigned_event() -> EventEnvelope:
    """Standard fixture for incident.assigned."""
    return EventEnvelope(
        event_id=SAMPLE_EVENT_ASSIGNED_ID,
        event_type=EventType.INCIDENT_ASSIGNED,
        incident_id=SAMPLE_INCIDENT_ID,
        occurred_at=datetime(2026, 11, 2, 9, 35, 0, tzinfo=UTC),
        schema_version=1,
        request_id=SAMPLE_REQUEST_ID,
    )


def get_fixture_priority_changed_event() -> EventEnvelope:
    """Standard fixture for incident.priority_changed."""
    return EventEnvelope(
        event_id=SAMPLE_EVENT_PRIORITY_ID,
        event_type=EventType.INCIDENT_PRIORITY_CHANGED,
        incident_id=SAMPLE_INCIDENT_ID,
        occurred_at=datetime(2026, 11, 2, 9, 40, 0, tzinfo=UTC),
        schema_version=1,
        request_id=SAMPLE_REQUEST_ID,
    )


def get_fixture_sla_escalated_event() -> EventEnvelope:
    """Standard fixture for sla.escalated."""
    return EventEnvelope(
        event_id=SAMPLE_EVENT_ESCALATED_ID,
        event_type=EventType.SLA_ESCALATED,
        incident_id=SAMPLE_INCIDENT_ID,
        occurred_at=datetime(2026, 11, 2, 9, 45, 0, tzinfo=UTC),
        schema_version=1,
        request_id=SAMPLE_REQUEST_ID,
    )


def get_invalid_event_payloads() -> list[dict[str, Any]]:
    """Collection of invalid payloads for negative testing."""
    return [
        # Case 1: Missing mandatory incident_id
        {
            "event_id": str(uuid.uuid4()),
            "event_type": "incident.reported",
            "occurred_at": "2026-11-02T09:30:00Z",
            "schema_version": 1,
            "request_id": str(uuid.uuid4()),
        },
        # Case 2: Unknown/unsupported event type
        {
            "event_id": str(uuid.uuid4()),
            "event_type": "incident.deleted_unsupported",
            "incident_id": str(SAMPLE_INCIDENT_ID),
            "occurred_at": "2026-11-02T09:30:00Z",
            "schema_version": 1,
            "request_id": str(uuid.uuid4()),
        },
        # Case 3: Invalid UUID string format
        {
            "event_id": "not-a-valid-uuid",
            "event_type": "incident.reported",
            "incident_id": str(SAMPLE_INCIDENT_ID),
            "occurred_at": "2026-11-02T09:30:00Z",
            "schema_version": 1,
            "request_id": str(uuid.uuid4()),
        },
        # Case 4: Extra forbidden fields (preventing sensitive data leakage in envelope)
        {
            "event_id": str(uuid.uuid4()),
            "event_type": "incident.reported",
            "incident_id": str(SAMPLE_INCIDENT_ID),
            "occurred_at": "2026-11-02T09:30:00Z",
            "schema_version": 1,
            "request_id": str(uuid.uuid4()),
            "sensitive_description": "Leak of user description or password",
        },
    ]


def get_fixture_state_changed_event() -> EventEnvelope:
    """Standard fixture for incident.state_changed."""
    return EventEnvelope(
        event_id=SAMPLE_EVENT_STATE_CHANGED_ID,
        event_type=EventType.INCIDENT_STATE_CHANGED,
        incident_id=SAMPLE_INCIDENT_ID,
        occurred_at=datetime(2026, 11, 2, 9, 50, 0, tzinfo=UTC),
        schema_version=1,
        request_id=SAMPLE_REQUEST_ID,
    )


def get_fixture_commented_event() -> EventEnvelope:
    """Standard fixture for incident.commented."""
    return EventEnvelope(
        event_id=SAMPLE_EVENT_COMMENTED_ID,
        event_type=EventType.INCIDENT_COMMENTED,
        incident_id=SAMPLE_INCIDENT_ID,
        occurred_at=datetime(2026, 11, 2, 9, 55, 0, tzinfo=UTC),
        schema_version=1,
        request_id=SAMPLE_REQUEST_ID,
    )


def get_fixture_supplemented_event() -> EventEnvelope:
    """Standard fixture for incident.supplemented."""
    return EventEnvelope(
        event_id=SAMPLE_EVENT_SUPPLEMENTED_ID,
        event_type=EventType.INCIDENT_SUPPLEMENTED,
        incident_id=SAMPLE_INCIDENT_ID,
        occurred_at=datetime(2026, 11, 2, 10, 0, 0, tzinfo=UTC),
        schema_version=1,
        request_id=SAMPLE_REQUEST_ID,
    )


def get_fixture_inbox_mappings() -> tuple[InboxEventMappingRule, ...]:
    """Canonical event -> inbox recipient/kind/deep-link mapping rules (N5-NC9)."""
    return EVENT_INBOX_MAPPING_RULES


def get_fixture_inbox_dtos() -> list[InboxNotificationDTO]:
    """Deterministic inbox DTO fixtures covering reporter and staff portal mappings."""
    samples = [
        (
            uuid.UUID("71000000-0000-4000-8000-000000000001"),
            build_inbox_notification_payload(
                event_id=SAMPLE_EVENT_REPORTED_ID,
                event_type=EventType.INCIDENT_REPORTED,
                kind=InboxNotificationKind.INCIDENT_REPORTED,
                incident_id=SAMPLE_INCIDENT_ID,
                recipient_user_id=SAMPLE_REPORTER_USER_ID,
                recipient_role="reporter",
                occurred_at=SAMPLE_TIMESTAMP_UTC,
                category="water_leak",
            ),
        ),
        (
            uuid.UUID("71000000-0000-4000-8000-000000000002"),
            build_inbox_notification_payload(
                event_id=SAMPLE_EVENT_ASSIGNED_ID,
                event_type=EventType.INCIDENT_ASSIGNED,
                kind=InboxNotificationKind.INCIDENT_ASSIGNED,
                incident_id=SAMPLE_INCIDENT_ID,
                recipient_user_id=SAMPLE_HANDLER_USER_ID,
                recipient_role="handler",
                occurred_at=datetime(2026, 11, 2, 9, 35, 0, tzinfo=UTC),
                department_name="Cơ sở vật chất",
                priority="p2",
            ),
        ),
        (
            uuid.UUID("71000000-0000-4000-8000-000000000003"),
            build_inbox_notification_payload(
                event_id=SAMPLE_EVENT_PRIORITY_ID,
                event_type=EventType.INCIDENT_PRIORITY_CHANGED,
                kind=InboxNotificationKind.P1_ALERT,
                incident_id=SAMPLE_INCIDENT_ID,
                recipient_user_id=SAMPLE_MANAGER_USER_ID,
                recipient_role="department_manager",
                occurred_at=datetime(2026, 11, 2, 9, 40, 0, tzinfo=UTC),
                department_name="Điện và an toàn",
                priority="p1",
            ),
        ),
        (
            uuid.UUID("71000000-0000-4000-8000-000000000004"),
            build_inbox_notification_payload(
                event_id=SAMPLE_EVENT_ESCALATED_ID,
                event_type=EventType.SLA_ESCALATED,
                kind=InboxNotificationKind.SLA_ESCALATED,
                incident_id=SAMPLE_INCIDENT_ID,
                recipient_user_id=SAMPLE_MANAGER_USER_ID,
                recipient_role="department_manager",
                occurred_at=datetime(2026, 11, 2, 9, 45, 0, tzinfo=UTC),
                priority="p1",
            ),
        ),
        (
            uuid.UUID("71000000-0000-4000-8000-000000000005"),
            build_inbox_notification_payload(
                event_id=SAMPLE_EVENT_STATE_CHANGED_ID,
                event_type=EventType.INCIDENT_STATE_CHANGED,
                kind=InboxNotificationKind.PUBLIC_STATE_UPDATED,
                incident_id=SAMPLE_INCIDENT_ID,
                recipient_user_id=SAMPLE_REPORTER_USER_ID,
                recipient_role="reporter",
                occurred_at=datetime(2026, 11, 2, 9, 50, 0, tzinfo=UTC),
                public_state="in_progress",
            ),
        ),
        (
            uuid.UUID("71000000-0000-4000-8000-000000000006"),
            build_inbox_notification_payload(
                event_id=SAMPLE_EVENT_COMMENTED_ID,
                event_type=EventType.INCIDENT_COMMENTED,
                kind=InboxNotificationKind.PUBLIC_COMMENT_ADDED,
                incident_id=SAMPLE_INCIDENT_ID,
                recipient_user_id=SAMPLE_REPORTER_USER_ID,
                recipient_role="reporter",
                occurred_at=datetime(2026, 11, 2, 9, 55, 0, tzinfo=UTC),
            ),
        ),
        (
            uuid.UUID("71000000-0000-4000-8000-000000000007"),
            build_inbox_notification_payload(
                event_id=SAMPLE_EVENT_SUPPLEMENTED_ID,
                event_type=EventType.INCIDENT_SUPPLEMENTED,
                kind=InboxNotificationKind.INCIDENT_SUPPLEMENTED,
                incident_id=SAMPLE_INCIDENT_ID,
                recipient_user_id=SAMPLE_HANDLER_USER_ID,
                recipient_role="handler",
                occurred_at=datetime(2026, 11, 2, 10, 0, 0, tzinfo=UTC),
            ),
        ),
    ]
    return [
        InboxNotificationDTO(
            id=item_id,
            event_id=prepared.event_id,
            event_type=prepared.event_type,
            kind=prepared.kind,
            incident_id=prepared.incident_id,
            recipient_user_id=prepared.recipient_user_id,
            title=prepared.title,
            summary=prepared.summary,
            deep_link=prepared.deep_link,
            is_read=False,
            read_at=None,
            occurred_at=prepared.occurred_at,
            created_at=prepared.occurred_at,
        )
        for item_id, prepared in samples
    ]
