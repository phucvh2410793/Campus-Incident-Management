from datetime import UTC, datetime, timedelta
from typing import Literal

Priority = Literal["p1", "p2", "p3"]

ACKNOWLEDGEMENT_SLA = {
    "p1": timedelta(minutes=15),
    "p2": timedelta(hours=2),
    "p3": timedelta(hours=8),
}

REVIEW_ALERT_SLA = timedelta(minutes=15)
CATEGORY_REVIEW_SLA = {
    "facility_damage": timedelta(minutes=30),
    "sanitation": timedelta(minutes=30),
    "student_service": timedelta(hours=1),
    "lost_found": timedelta(hours=2),
}


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Datetime must include a timezone.")
    return value.astimezone(UTC)


def calculate_deadline(reported_at: datetime, priority: Priority) -> datetime:
    """Calculate the acknowledgement deadline from the report time."""
    reported_at_utc = _as_utc(reported_at)
    return reported_at_utc + ACKNOWLEDGEMENT_SLA[priority]


def should_escalate(
    reported_at: datetime,
    priority: Priority,
    now: datetime,
    acknowledged_at: datetime | None = None,
    resolved: bool = False,
    closed: bool = False,
) -> bool:
    """Return whether an incident is eligible for acknowledgement escalation."""
    now_utc = _as_utc(now)
    deadline = calculate_deadline(reported_at, priority)

    if resolved or closed:
        return False

    if acknowledged_at is not None and _as_utc(acknowledged_at) <= now_utc:
        return False

    return now_utc >= deadline


def calculate_review_deadline(reported_at: datetime, category: str | None = None) -> datetime:
    """Deadline for reviewing an incident that needs manual triage."""
    return _as_utc(reported_at) + CATEGORY_REVIEW_SLA.get(category, REVIEW_ALERT_SLA)


def should_alert_for_review(
    reported_at: datetime,
    now: datetime,
    triage_required: bool,
    category: str | None = None,
) -> bool:
    """Signal a review when a triage case has waited past its deadline."""
    return triage_required and _as_utc(now) >= calculate_review_deadline(reported_at, category)
