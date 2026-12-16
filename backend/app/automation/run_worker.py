"""Run the outbox dispatcher as a standalone process.

Usage (from ``backend/``)::

    python -m app.automation.run_worker            # run until Ctrl+C / SIGTERM
    python -m app.automation.run_worker --once     # drain the queue once
    python -m app.automation.run_worker --recover  # re-queue expired leases, then exit

Configuration is read from the environment (see ``app.automation.config``):

- ``CIM_OUTBOX_WEBHOOK_URL`` or ``N8N_WEBHOOK_URL`` (default localhost:5678)
- ``CIM_OUTBOX_POLL_INTERVAL_SECONDS``, ``CIM_OUTBOX_BATCH_SIZE``
- ``CIM_OUTBOX_LEASE_SECONDS``, ``CIM_OUTBOX_BACKOFF_BASE_SECONDS``
- ``CIM_WEBHOOK_HMAC_SECRET`` (required outside local development)
"""

import argparse
import json
import logging
import sys
import time
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from app.automation.config import OutboxSettings
from app.automation.repository import NotificationRepository, OutboxRepository
from app.automation.webhook import sanitize_error_message
from app.automation.worker import OutboxWorkerStub
from app.db import SessionLocal

logger = logging.getLogger(__name__)


def build_worker(settings: OutboxSettings) -> OutboxWorkerStub:
    return OutboxWorkerStub.from_settings(session_factory=SessionLocal, settings=settings)


def check_worker_heartbeat(
    heartbeat_path: str | Path,
    *,
    max_age_seconds: float = 30.0,
    now: datetime | None = None,
) -> tuple[bool, dict[str, object]]:
    """Inspect a supervised worker heartbeat file and evaluate liveness."""
    path = Path(heartbeat_path)
    if not path.exists():
        return False, {"healthy": False, "reason": "heartbeat_missing", "path": str(path)}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, {"healthy": False, "reason": f"heartbeat_unreadable: {exc}"}

    raw_ts = data.get("last_heartbeat_at")
    status = data.get("status")
    if not isinstance(raw_ts, str):
        return False, {"healthy": False, "reason": "heartbeat_timestamp_missing", "data": data}

    try:
        ts = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
    except ValueError:
        return False, {"healthy": False, "reason": "heartbeat_timestamp_invalid", "data": data}

    current = now or datetime.now(UTC)
    age_seconds = max(0.0, (current - ts.astimezone(UTC)).total_seconds())
    healthy = status == "running" and age_seconds <= max_age_seconds
    return healthy, {
        "healthy": healthy,
        "status": status,
        "age_seconds": round(age_seconds, 3),
        "max_age_seconds": max_age_seconds,
        "worker_id": data.get("worker_id"),
        "pid": data.get("pid"),
        "restarts": data.get("restarts", 0),
        "cycles": data.get("cycles", 0),
        "processed": data.get("processed", 0),
    }


def run_supervised(
    settings: OutboxSettings,
    *,
    max_cycles: int | None = None,
    worker_builder=build_worker,
    sleep=time.sleep,
) -> int:
    """Run the outbox worker under supervision with automatic bounded-backoff restarts."""
    restarts = 0
    while True:
        worker = worker_builder(settings)
        worker.write_heartbeat(status="running", restarts=restarts)
        try:
            worker.run_forever(
                poll_interval_seconds=settings.poll_interval_seconds,
                install_signal_handlers=True,
                max_cycles=max_cycles,
            )
            return 0
        except Exception as exc:  # noqa: BLE001 - supervisor restarts unexpected failures
            restarts += 1
            sanitized = sanitize_error_message(str(exc))
            worker.write_heartbeat(status="restarting", restarts=restarts, last_error=sanitized)
            logger.exception(
                "Supervised outbox worker crashed (restart #%d): %s", restarts, sanitized
            )
            if settings.supervisor_max_restarts > 0 and restarts > settings.supervisor_max_restarts:
                worker.write_heartbeat(status="failed", restarts=restarts, last_error=sanitized)
                logger.error(
                    "Supervised worker exceeded max restarts (%d); exiting",
                    settings.supervisor_max_restarts,
                )
                return 1
            backoff = min(
                settings.supervisor_restart_backoff_seconds * (2 ** min(restarts - 1, 6)),
                float(settings.max_backoff_seconds),
            )
            sleep(backoff)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CIM outbox dispatcher and dead-letter admin CLI")
    parser.add_argument("--once", action="store_true", help="process one batch and exit")
    parser.add_argument(
        "--recover",
        action="store_true",
        help="re-queue events with expired leases and exit",
    )
    parser.add_argument("--cycles", type=int, default=None, help="stop after N poll cycles")
    parser.add_argument("--log-level", default="INFO")

    # W7 Admin operations
    parser.add_argument("--list-failed", action="store_true", help="list dead-letter outbox events")
    parser.add_argument(
        "--retry-event",
        type=str,
        default=None,
        help="UUID of a failed outbox event to re-queue (requires --reason)",
    )
    parser.add_argument(
        "--list-notifications",
        action="store_true",
        help="list notifications (filter with --status)",
    )
    parser.add_argument(
        "--status",
        type=str,
        default=None,
        help="status filter for --list-notifications (sent/failed/uncertain/pending)",
    )
    parser.add_argument(
        "--retry-notification",
        type=str,
        default=None,
        help="UUID of a failed or uncertain notification to re-queue (requires --reason)",
    )
    parser.add_argument(
        "--reason",
        type=str,
        default=None,
        help="mandatory explanation required for administrative retry operations",
    )
    # W8 Periodic SLA check
    parser.add_argument(
        "--check-sla",
        action="store_true",
        help="trigger one SLA deadline review cycle and report escalations",
    )
    # N5-NC10 Supervised worker & liveness healthcheck
    parser.add_argument(
        "--supervised",
        action="store_true",
        help="run worker under supervision with heartbeat file and bounded-backoff restarts",
    )
    parser.add_argument(
        "--heartbeat-file",
        type=str,
        default=None,
        help="path to JSON heartbeat file for supervised worker monitoring",
    )
    parser.add_argument(
        "--healthcheck",
        action="store_true",
        help="verify supervised worker heartbeat freshness and exit 0 (healthy) or 1",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    # 1. Admin CLI commands: inspect & retry
    if args.list_failed:
        with SessionLocal() as session:
            repo = OutboxRepository(session)
            failed = repo.list_failed_events(limit=50)
            print(f"Found {len(failed)} dead-letter event(s):")
            for ev in failed:
                err = sanitize_error_message(ev.error_message)
                print(
                    f"  - ID: {ev.id} | Type: {ev.event_type} | "
                    f"Attempts: {ev.attempt_count}/{ev.max_attempts} | Error: {err}"
                )
            return 0

    if args.retry_event:
        if not args.reason or not args.reason.strip():
            logger.error("--reason is strictly required when performing an admin retry")
            print("Error: --reason is required for admin retry")
            return 1
        try:
            event_id = uuid.UUID(args.retry_event)
        except ValueError:
            print(f"Error: Invalid event UUID '{args.retry_event}'")
            return 1
        with SessionLocal() as session:
            repo = OutboxRepository(session)
            success = repo.retry_event_admin(event_id, reason=args.reason)
            session.commit()
            if success:
                print(f"Successfully requeued outbox event {event_id} with reason: '{args.reason}'")
                return 0
            print(f"Outbox event {event_id} not found")
            return 1

    if args.list_notifications:
        with SessionLocal() as session:
            repo = NotificationRepository(session)
            notifs = repo.list_notifications(status=args.status, limit=50)
            status_desc = f" with status '{args.status}':" if args.status else ":"
            print(f"Found {len(notifs)} notification(s){status_desc}")
            for n in notifs:
                err = sanitize_error_message(n.error_message) if n.error_message else "None"
                print(
                    f"  - ID: {n.id} | Event: {n.event_id} | Kind: {n.kind} | "
                    f"Status: {n.status} | MsgID: {n.provider_message_id} | Err: {err}"
                )
            return 0

    if args.retry_notification:
        if not args.reason or not args.reason.strip():
            logger.error("--reason is strictly required when performing an admin retry")
            print("Error: --reason is required for admin retry")
            return 1
        try:
            notif_id = uuid.UUID(args.retry_notification)
        except ValueError:
            print(f"Error: Invalid notification UUID '{args.retry_notification}'")
            return 1
        with SessionLocal() as session:
            repo = NotificationRepository(session)
            success = repo.retry_notification_admin(notif_id, reason=args.reason)
            session.commit()
            if success:
                print(f"Successfully requeued notification {notif_id} with reason: '{args.reason}'")
                return 0
            print(f"Notification {notif_id} not found")
            return 1

    if args.check_sla:
        from datetime import UTC, datetime

        from app.sla.service import SlaEscalationService

        with SessionLocal() as session:
            try:
                checked, created = SlaEscalationService(session).check(now=datetime.now(UTC))
                session.commit()
                print(
                    f"SLA check completed: {checked} incident(s) checked, "
                    f"{created} escalation(s) created"
                )
                return 0
            except Exception as e:
                session.rollback()
                logger.exception("SLA check failed: %s", e)
                print(f"Error: SLA check failed: {e}")
                return 1

    # 2. Normal worker dispatch operations
    settings = OutboxSettings.from_env()
    if args.heartbeat_file:
        settings = replace(settings, heartbeat_path=args.heartbeat_file)

    if args.healthcheck:
        hb_path = settings.heartbeat_path
        if not hb_path:
            print(
                json.dumps(
                    {
                        "healthy": False,
                        "reason": "heartbeat_path_not_configured",
                    }
                )
            )
            return 1
        healthy, report = check_worker_heartbeat(
            hb_path, max_age_seconds=settings.heartbeat_max_age_seconds
        )
        print(json.dumps(report))
        return 0 if healthy else 1

    if not settings.enabled:
        logger.warning("Outbox dispatching disabled via CIM_OUTBOX_DISPATCH_ENABLED")
        return 0

    if args.supervised:
        return run_supervised(settings, max_cycles=args.cycles)

    worker = build_worker(settings)

    try:
        if args.recover:
            recovered = worker.recover_interrupted_events()
            logger.info("Recovered %d interrupted event(s)", recovered)
            return 0

        if args.once:
            counts = worker.run_once()
            logger.info("Cycle finished: %s", counts)
            return 0 if counts["failed"] == 0 and counts["dead_lettered"] == 0 else 1

        worker.run_forever(
            poll_interval_seconds=settings.poll_interval_seconds,
            install_signal_handlers=True,
            max_cycles=args.cycles,
        )
        return 0
    except Exception:  # noqa: BLE001 - CLI must exit cleanly with a non-zero code
        logger.exception("Outbox dispatcher stopped because of an unrecoverable error")
        return 1


if __name__ == "__main__":
    sys.exit(main())
