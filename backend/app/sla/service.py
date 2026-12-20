import uuid
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.automation.publisher import OutboxEventPublisher
from app.automation.schemas import EventType
from app.incidents.models import Incident
from app.sla.clock import require_utc
from app.sla.models import Escalation
from app.sla.policy import calculate_deadline, calculate_review_deadline

ESCALATION_REASON = "Acknowledgement SLA exceeded"
REVIEW_ESCALATION_REASON = "Manual triage review SLA exceeded"
REVIEW_ESCALATION_PRIORITY = "review"


class SlaEscalationService:
    """Atomically create acknowledgement and manual-triage review SLA escalations."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def check(self, now: datetime | None = None) -> tuple[int, int]:
        checked_at = require_utc(now or datetime.now(UTC))
        request_id = uuid.uuid4()

        # Deadlines are intentionally not paused while awaiting additional information.
        candidate_ids = self.db.scalars(
            select(Incident.id)
            .where(
                Incident.status.in_(("reported", "assigned")),
                or_(Incident.priority.is_not(None), Incident.triage_required.is_(True)),
                Incident.acknowledged_at.is_(None),
                Incident.resolved_at.is_(None),
                Incident.closed_at.is_(None),
            )
            .order_by(Incident.reported_at, Incident.id)
        ).all()

        checked_count = 0
        escalations_created = 0

        for incident_id in candidate_ids:
            incident = self.db.scalar(
                select(Incident)
                .where(Incident.id == incident_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )

            if incident is None:
                continue

            checked_count += 1

            # Recheck all mutable conditions after acquiring the row lock.
            if (
                incident.status not in ("reported", "assigned")
                or incident.acknowledged_at is not None
                or incident.resolved_at is not None
                or incident.closed_at is not None
                or (incident.priority is None and not incident.triage_required)
            ):
                continue

            # Currently one escalation level per incident.
            # Do not create another record when a scheduled job is retried.
            if incident.escalation_level >= 1:
                continue

            if incident.priority is not None:
                deadline = incident.acknowledgment_deadline_at or calculate_deadline(
                    incident.reported_at,
                    incident.priority,
                )
                escalation_priority = incident.priority
                reason = ESCALATION_REASON
            else:
                deadline = calculate_review_deadline(incident.reported_at, incident.category)
                escalation_priority = REVIEW_ESCALATION_PRIORITY
                reason = REVIEW_ESCALATION_REASON

            deadline = require_utc(deadline)

            if checked_at < deadline:
                continue

            existing = self.db.scalar(
                select(Escalation.id).where(
                    Escalation.incident_id == incident.id,
                    Escalation.level == 1,
                )
            )
            if existing is not None:
                incident.escalation_level = max(incident.escalation_level, 1)
                continue

            self.db.add(
                Escalation(
                    incident_id=incident.id,
                    level=1,
                    priority=escalation_priority,
                    deadline_at=deadline,
                    escalated_at=checked_at,
                    reason=reason,
                )
            )

            incident.escalation_level = 1

            OutboxEventPublisher(self.db).create_and_publish(
                event_type=EventType.SLA_ESCALATED,
                incident_id=incident.id,
                request_id=request_id,
                occurred_at=checked_at,
            )

            self.db.flush()
            escalations_created += 1

        return checked_count, escalations_created
