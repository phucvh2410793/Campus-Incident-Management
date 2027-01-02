"""End-to-end N5-NC10 verification & evidence generator.

Demonstrates and verifies all N5-NC10 acceptance criteria in one reproducible run:
1. Supervised worker heartbeat + healthcheck.
2. Real TCP RFC-5321 SMTP test mailbox delivery for new events:
   - incident.information_requested -> reporter (/incidents/{id})
   - incident.information_replied   -> handler (/staff/incidents/{id})
   - incident.resolution_feedback   -> handler (/staff/incidents/{id})
   - incident.commented (public)    -> reporter (/incidents/{id})
   - incident.supplemented          -> handler (/staff/incidents/{id})
   - incident.state_changed         -> reporter (/incidents/{id})
   - incident.commented (internal)  -> staff inbox only, 0 emails to reporter
3. Event + Execution (run_id) + Notification (sent, provider_message_id) + Mailbox proof.
4. Replay/duplicate suppression (0 duplicate emails, 0 duplicate inbox items).
5. Inbox / deep link / live permission enforcement.
6. Resilience: n8n down -> restart -> recovery, dead-letter + admin retry with reason,
   and real SMTP mid-DATA disconnect -> uncertain (zero blind retries).

Usage (from repository root):

    backend/.venv/Scripts/python.exe scripts/verify-n5-nc10-e2e.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(BACKEND_DIR / "tests") not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR / "tests"))

from app.auth.dependencies import get_current_user, get_db
from app.auth.policy import Principal, get_principal
from app.automation.models import (
    InboxNotification,
    Notification,
    OutboxEvent,
)
from app.automation.notifications import (
    build_information_requested_notification,
    dispatch_notification_task,
)
from app.automation.publisher import OutboxEventPublisher
from app.automation.router import router as automation_router
from app.automation.run_worker import check_worker_heartbeat
from app.automation.schemas import EventType
from app.automation.service_auth import get_optional_db, token_manager
from app.automation.webhook import WebhookDispatcher
from app.automation.worker import OutboxWorkerStub
from app.incidents.models import Incident
from app.models import Department, User
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from test_automation_nc10_e2e import (
    LocalEventProcessorWebhook,
    LocalSmtpMailboxServer,
)

SERVICE_TOKEN = "cim-service-internal-secret-token-demo"
WEBHOOK_SECRET = "change-me-nc10-local-verification-secret"


def run_e2e_verification() -> dict[str, Any]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.connect() as conn:
        conn.connection.driver_connection.create_function(
            "jsonb_typeof",
            1,
            lambda val: "object" if isinstance(json.loads(val), dict) else "array",
        )
        Department.__table__.create(conn)
        User.__table__.create(conn)
        Incident.__table__.create(conn)
        OutboxEvent.__table__.create(conn)
        Notification.__table__.create(conn)
        InboxNotification.__table__.create(conn)
        conn.commit()
    SessionFactory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    mailbox = LocalSmtpMailboxServer()
    mailbox.start()
    os.environ["CIM_SMTP_HOST"] = mailbox.host
    os.environ["CIM_SMTP_PORT"] = str(mailbox.port)
    os.environ["CIM_WEBHOOK_HMAC_SECRET"] = WEBHOOK_SECRET
    os.environ["CIM_INTERNAL_SERVICE_BEARER_TOKENS"] = SERVICE_TOKEN
    token_manager.reload_from_env()

    with SessionFactory() as db:
        dept_it = Department(id=uuid.uuid4(), name="IT/Security", is_active=True)
        dept_other = Department(id=uuid.uuid4(), name="Cơ sở vật chất", is_active=True)
        db.add_all([dept_it, dept_other])
        db.flush()

        reporter = User(
            id=uuid.uuid4(),
            email="reporter@demo.invalid",
            display_name="Demo Reporter",
            password_hash="argon2-placeholder",
            role="reporter",
            department_id=None,
            is_active=True,
        )
        handler = User(
            id=uuid.uuid4(),
            email="handler@demo.invalid",
            display_name="Demo Handler",
            password_hash="argon2-placeholder",
            role="handler",
            department_id=dept_it.id,
            is_active=True,
        )
        outsider = User(
            id=uuid.uuid4(),
            email="outsider@demo.invalid",
            display_name="Other Dept Handler",
            password_hash="argon2-placeholder",
            role="handler",
            department_id=dept_other.id,
            is_active=True,
        )
        db.add_all([reporter, handler, outsider])
        db.flush()

        incident = Incident(
            id=uuid.uuid4(),
            reporter_id=reporter.id,
            category="phishing",
            title="Phishing incident for NC10 E2E verification",
            description="Private incident description that must never appear in outbound email",
            building="Building A21",
            answers={"interaction": "entered_information"},
            status="assigned",
            severity="high",
            priority="p1",
            department_id=dept_it.id,
            assigned_handler_id=handler.id,
            triage_required=False,
            version=1,
            reported_at=datetime.now(UTC),
        )
        db.add(incident)
        db.commit()

    active_user = {"user": reporter}
    app = FastAPI()
    app.include_router(automation_router)

    def _db():
        db = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    def _current_user() -> User:
        with SessionFactory() as db:
            live = db.get(User, active_user["user"].id)
            assert live is not None
            return live

    def _principal() -> Principal:
        u = _current_user()
        return Principal(
            user_id=str(u.id),
            role=u.role,
            department_id=str(u.department_id) if u.department_id else None,
        )

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_optional_db] = _db
    app.dependency_overrides[get_current_user] = _current_user
    app.dependency_overrides[get_principal] = _principal

    client = TestClient(app)
    webhook = LocalEventProcessorWebhook(client, SERVICE_TOKEN)
    webhook.start()

    evidence: dict[str, Any] = {
        "verified_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "smtp_mailbox": f"{mailbox.host}:{mailbox.port}",
        "incident_id": str(incident.id),
        "traces": [],
        "checks": {},
    }

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            hb_path = Path(tmpdir) / "n5-worker-heartbeat.json"
            dispatcher = WebhookDispatcher(url=webhook.url, secret=WEBHOOK_SECRET)
            worker = OutboxWorkerStub(
                session_factory=SessionFactory,
                dispatcher=dispatcher,
                batch_size=20,
                heartbeat_path=hb_path,
                sleep=lambda _s: None,
            )

            # 1. Publish all new activity events + state_changed + internal comment
            event_specs = [
                (EventType.INFORMATION_REQUESTED, {"actor_id": str(handler.id)}),
                (EventType.INFORMATION_REPLIED, {"actor_id": str(reporter.id)}),
                (EventType.RESOLUTION_FEEDBACK, {"actor_id": str(reporter.id)}),
                (
                    EventType.INCIDENT_COMMENTED,
                    {
                        "visibility": "public",
                        "author_role": "handler",
                        "actor_id": str(handler.id),
                    },
                ),
                (EventType.INCIDENT_SUPPLEMENTED, {"actor_id": str(reporter.id)}),
                (EventType.INCIDENT_STATE_CHANGED, {"public_state": "in_progress"}),
                (
                    EventType.INCIDENT_COMMENTED,
                    {
                        "visibility": "internal",
                        "author_role": "handler",
                        "actor_id": str(outsider.id),
                    },
                ),
            ]

            event_ids: list[tuple[EventType, uuid.UUID]] = []
            with SessionFactory() as db:
                pub = OutboxEventPublisher(db)
                for ev_type, extra in event_specs:
                    env = pub.create_and_publish(
                        event_type=ev_type,
                        incident_id=incident.id,
                        request_id=uuid.uuid4(),
                    )
                    db.flush()
                    rec = db.get(OutboxEvent, env.event_id)
                    assert rec is not None
                    rec.payload = {**(rec.payload or {}), **extra}
                    event_ids.append((ev_type, env.event_id))
                db.commit()

            # Run 1 supervised-style cycle with heartbeat writing
            worker.write_heartbeat(status="running", restarts=0)
            hb_healthy, hb_info = check_worker_heartbeat(hb_path, max_age_seconds=30.0)
            worker.run_forever(poll_interval_seconds=0.01, max_cycles=1)
            evidence["checks"]["supervised_worker_heartbeat"] = {
                "healthy_while_running": hb_healthy,
                "worker_id": hb_info.get("worker_id"),
                "processed": worker._totals["processed"],
            }

            mail_idx = 0
            with SessionFactory() as db:
                for idx, (ev_type, ev_id) in enumerate(event_ids):
                    ev = db.get(OutboxEvent, ev_id)
                    notif = db.scalar(
                        select(Notification).where(Notification.event_id == ev_id)
                    )
                    inbox = db.scalar(
                        select(InboxNotification).where(
                            InboxNotification.event_id == ev_id
                        )
                    )
                    exec_info = webhook.executions[idx]
                    is_internal = idx == len(event_ids) - 1
                    mail_entry: dict[str, Any] | None = None
                    if not is_internal:
                        m = mailbox.messages[mail_idx]
                        mail_idx += 1
                        mail_entry = {
                            "to": m.to_header,
                            "subject": m.subject,
                            "message_id": m.message_id,
                        }
                    evidence["traces"].append(
                        {
                            "event_id": str(ev_id),
                            "event_type": ev_type.value,
                            "outbox_status": ev.status if ev else None,
                            "execution_run_id": exec_info["run_id"],
                            "notification_id": str(notif.id) if notif else None,
                            "notification_status": notif.status if notif else None,
                            "provider_message_id": notif.provider_message_id
                            if notif
                            else None,
                            "inbox_id": str(inbox.id) if inbox else None,
                            "inbox_deep_link": inbox.deep_link if inbox else None,
                            "mailbox_captured": mail_entry,
                        }
                    )

            # 2. Replay check (no duplicates)
            count_before_replay = len(mailbox.messages)
            with SessionFactory() as db:
                first_ev = db.get(OutboxEvent, event_ids[0][1])
                assert first_ev is not None
                dispatcher.dispatch(first_ev)
            evidence["checks"]["duplicate_suppression"] = {
                "replay_marked_duplicate": webhook.executions[-1]["duplicate"],
                "mailbox_count_before": count_before_replay,
                "mailbox_count_after": len(mailbox.messages),
            }

            # 3. Inbox / deep link / permissions
            active_user["user"] = reporter
            rep_inbox = client.get("/api/v1/inbox").json()
            first_item_id = rep_inbox["items"][0]["id"]
            open_ok = client.get(f"/api/v1/inbox/{first_item_id}/open")
            active_user["user"] = outsider
            cross_user_blocked = client.get(
                f"/api/v1/inbox/{first_item_id}/open"
            ).status_code
            evidence["checks"]["inbox_permissions"] = {
                "reporter_unread_count": rep_inbox["unread_count"],
                "reporter_open_status": open_ok.status_code,
                "reporter_deep_link": open_ok.json().get("deep_link"),
                "outsider_open_status": cross_user_blocked,
            }

            # 4. n8n down -> restart -> recovery
            port = int(webhook.url.rsplit(":", 1)[1].split("/")[0])
            webhook.stop()
            with SessionFactory() as db:
                down_env = OutboxEventPublisher(db).create_and_publish(
                    event_type=EventType.INFORMATION_REQUESTED,
                    incident_id=incident.id,
                    request_id=uuid.uuid4(),
                )
                db.commit()
            down_counts = worker.run_once()
            with SessionFactory() as db:
                down_ev = db.get(OutboxEvent, down_env.event_id)
                assert down_ev is not None
                down_ev.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
                db.commit()
            webhook.start(port=port)
            up_counts = worker.run_once()
            evidence["checks"]["n8n_down_recovery"] = {
                "down_failed_retryable": down_counts["failed"],
                "up_processed": up_counts["processed"],
            }

            # 5. Dead-letter + Admin retry with reason
            webhook.force_status_code = 422
            with SessionFactory() as db:
                dlq_env = OutboxEventPublisher(db).create_and_publish(
                    event_type=EventType.INCIDENT_SUPPLEMENTED,
                    incident_id=incident.id,
                    request_id=uuid.uuid4(),
                )
                db.commit()
            dlq_counts = worker.run_once()
            webhook.force_status_code = None
            headers = {"Authorization": f"Bearer {SERVICE_TOKEN}"}
            retry_resp = client.post(
                f"/internal/events/{dlq_env.event_id}/retry",
                json={"reason": "NC10 E2E dead-letter recovery test"},
                headers=headers,
            )
            dlq_recovered = worker.run_once()
            evidence["checks"]["dead_letter_admin_retry"] = {
                "dead_lettered": dlq_counts["dead_lettered"],
                "admin_retry_status": retry_resp.status_code,
                "recovered_processed": dlq_recovered["processed"],
            }

            # 6. Uncertain real SMTP mid-DATA drop -> zero blind retry
            mailbox.mode = "drop_on_data"
            uncertain_ev_id = uuid.uuid4()
            uncertain_mail = build_information_requested_notification(
                incident_id=incident.id,
                reporter_user_id=reporter.id,
                reporter_email=reporter.email,
            )
            with SessionFactory() as db:
                u_notif, _, _ = dispatch_notification_task(
                    db, uncertain_ev_id, uncertain_mail
                )
                db.commit()
                u_id = u_notif.id
                u_status = u_notif.status
            conns_before = mailbox.connection_count
            mailbox.mode = "ok"
            with SessionFactory() as db:
                _, _, resent = dispatch_notification_task(
                    db, uncertain_ev_id, uncertain_mail
                )
            evidence["checks"]["uncertain_no_blind_retry"] = {
                "notification_id": str(u_id),
                "recorded_status": u_status,
                "automatic_replay_resent": resent,
                "smtp_connections_unchanged": mailbox.connection_count == conns_before,
            }

        return evidence
    finally:
        webhook.stop()
        mailbox.stop()
        engine.dispose()


def main() -> int:
    result = run_e2e_verification()
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
