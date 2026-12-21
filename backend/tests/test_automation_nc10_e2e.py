"""N5-NC10 end-to-end verification tests: supervised worker, real SMTP test mailbox,
inbox/link/permission checks, and n8n down/restart/retry/dead-letter/uncertain resilience.

All email assertions use a real local TCP RFC-5321 SMTP capture server (via CIM_SMTP_HOST /
CIM_SMTP_PORT) so delivery is verified across the real smtplib wire path without touching
external mail providers.
"""

from __future__ import annotations

import email
import email.policy
import json
import socket
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.dependencies import get_current_user, get_db
from app.auth.policy import Principal, get_principal
from app.automation.config import OutboxSettings
from app.automation.inbox import InboxService
from app.automation.models import InboxNotification, Notification, OutboxEvent
from app.automation.notifications import (
    NotificationKind,
    build_information_requested_notification,
    dispatch_notification_task,
)
from app.automation.publisher import OutboxEventPublisher
from app.automation.router import router as automation_router
from app.automation.run_worker import check_worker_heartbeat, run_supervised
from app.automation.schemas import EventType
from app.automation.service_auth import get_optional_db, token_manager
from app.automation.webhook import WebhookDispatcher
from app.automation.worker import OutboxWorkerStub
from app.incidents.models import Incident
from app.models import Department, User

TEST_SERVICE_TOKEN = "cim-service-internal-secret-token-demo"
TEST_WEBHOOK_SECRET = "nc10-local-test-hmac-secret-0123456789"


# ---------------------------------------------------------------------------
# Real Local RFC-5321 SMTP Test Mailbox Server
# ---------------------------------------------------------------------------


@dataclass
class CapturedMail:
    mail_from: str
    rcpt_to: list[str]
    raw_data: str
    subject: str
    to_header: str
    message_id: str
    body_text: str


class LocalSmtpMailboxServer:
    """Minimal RFC-5321 TCP SMTP capture server for real smtplib verification.

    Supports ``mode="ok"`` (capture message) and ``mode="drop_on_data"`` (close
    socket mid-DATA so SmtpTestEmailSender records ``uncertain``).
    """

    def __init__(self) -> None:
        self.messages: list[CapturedMail] = []
        self.connection_count: int = 0
        self.mode: str = "ok"
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self.host, self.port = self._sock.getsockname()
        self._sock.listen(16)
        self._sock.settimeout(0.2)
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        self._thread.join(timeout=2.0)

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _addr = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

    def _handle_client(self, conn: socket.socket) -> None:
        with self._lock:
            self.connection_count += 1
        try:
            conn.settimeout(3.0)
            conn.sendall(b"220 local-test-mailbox.invalid ESMTP ready\r\n")
            reader = conn.makefile("rwb", buffering=0)
            mail_from = ""
            rcpt_to: list[str] = []
            while True:
                line_bytes = reader.readline()
                if not line_bytes:
                    break
                line = line_bytes.decode("utf-8", errors="replace").strip()
                upper = line.upper()
                if upper.startswith("EHLO") or upper.startswith("HELO"):
                    conn.sendall(b"250-local-test-mailbox.invalid\r\n250 OK\r\n")
                elif upper.startswith("MAIL FROM:"):
                    mail_from = line.split(":", 1)[1].strip(" <>")
                    conn.sendall(b"250 OK\r\n")
                elif upper.startswith("RCPT TO:"):
                    rcpt_to.append(line.split(":", 1)[1].strip(" <>"))
                    conn.sendall(b"250 OK\r\n")
                elif upper == "DATA":
                    conn.sendall(b"354 End data with <CR><LF>.<CR><LF>\r\n")
                    if self.mode == "drop_on_data":
                        # Simulate network drop after SMTP DATA begins -> uncertain
                        conn.close()
                        return
                    data_lines: list[bytes] = []
                    while True:
                        chunk = reader.readline()
                        if not chunk or chunk in (b".\r\n", b".\n"):
                            break
                        if chunk.startswith(b".."):
                            chunk = chunk[1:]
                        data_lines.append(chunk)
                    raw_text = b"".join(data_lines).decode("utf-8", errors="replace")
                    parsed = email.message_from_string(raw_text, policy=email.policy.default)
                    body_part = parsed.get_body(preferencelist=("plain",))
                    body_text = body_part.get_content() if body_part else parsed.get_content()
                    with self._lock:
                        self.messages.append(
                            CapturedMail(
                                mail_from=mail_from,
                                rcpt_to=list(rcpt_to),
                                raw_data=raw_text,
                                subject=str(parsed.get("Subject", "")),
                                to_header=str(parsed.get("To", "")),
                                message_id=str(parsed.get("Message-ID", "")),
                                body_text=str(body_text),
                            )
                        )
                    conn.sendall(b"250 2.0.0 Queued in test mailbox\r\n")
                elif upper == "QUIT":
                    conn.sendall(b"221 Bye\r\n")
                    break
                elif upper == "RSET":
                    mail_from = ""
                    rcpt_to = []
                    conn.sendall(b"250 OK\r\n")
                else:
                    conn.sendall(b"250 OK\r\n")
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Local HTTP Webhook Server mirroring workflows/event-processor.json
# ---------------------------------------------------------------------------


class LocalEventProcessorWebhook:
    """Real HTTP server executing the exact n8n event-processor.json flow against backend."""

    def __init__(self, backend_client: TestClient, service_token: str) -> None:
        self.backend_client = backend_client
        self.service_token = service_token
        self.executions: list[dict[str, Any]] = []
        self._exec_seq = 0
        self._lock = threading.Lock()
        self.force_status_code: int | None = None
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.url: str = ""

    def start(self, port: int = 0) -> None:
        processor = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length)
                if processor.force_status_code is not None:
                    self.send_response(processor.force_status_code)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(
                        json.dumps({"error": f"forced_{processor.force_status_code}"}).encode()
                    )
                    return

                with processor._lock:
                    processor._exec_seq += 1
                    run_id = f"n8n-exec-{processor._exec_seq}"

                auth_headers = {"Authorization": f"Bearer {processor.service_token}"}
                verify_headers = {
                    **auth_headers,
                    "X-CIM-Event-ID": self.headers.get("X-CIM-Event-ID", ""),
                    "X-CIM-Timestamp": self.headers.get("X-CIM-Timestamp", ""),
                    "X-CIM-Signature": self.headers.get("X-CIM-Signature", ""),
                    "Content-Type": "application/json",
                }
                v_resp = processor.backend_client.post(
                    "/internal/webhooks/verify", content=raw_body, headers=verify_headers
                )
                if v_resp.status_code != 200 or v_resp.json().get("status") != "verified":
                    self._reply(401, {"status": "rejected", "run_id": run_id})
                    return

                event_id = json.loads(raw_body.decode("utf-8"))["event_id"]
                meta_resp = processor.backend_client.get(
                    f"/internal/events/{event_id}", headers=auth_headers
                )
                if meta_resp.status_code == 200 and meta_resp.json().get("status") == "done":
                    result = {
                        "status": "duplicate",
                        "duplicate": True,
                        "run_id": run_id,
                        "event_id": event_id,
                    }
                    processor.executions.append(result)
                    self._reply(200, result)
                    return

                eval_resp = processor.backend_client.post(
                    f"/internal/events/{event_id}/evaluate",
                    json={"run_id": run_id},
                    headers=auth_headers,
                )
                if eval_resp.status_code != 200:
                    processor.backend_client.post(
                        f"/internal/events/{event_id}/complete",
                        json={"run_id": run_id, "status": "failed", "error_code": "eval_failed"},
                        headers=auth_headers,
                    )
                    self._reply(502, {"status": "failed", "run_id": run_id})
                    return

                processor.backend_client.post(
                    f"/internal/events/{event_id}/complete",
                    json={"run_id": run_id, "status": "done"},
                    headers=auth_headers,
                )
                result = {
                    "status": "processed",
                    "duplicate": False,
                    "run_id": run_id,
                    "event_id": event_id,
                    "evaluation": eval_resp.json(),
                }
                processor.executions.append(result)
                self._reply(200, result)

            def _reply(self, code: int, body: dict[str, Any]) -> None:
                encoded = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

        self._server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        actual_port = self._server.server_address[1]
        self.url = f"http://127.0.0.1:{actual_port}/webhook/events"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def nc10_env(monkeypatch: pytest.MonkeyPatch):
    """Build isolated DB, FastAPI app, real SMTP test mailbox, and seed users/incident."""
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

    monkeypatch.setenv("CIM_SMTP_HOST", mailbox.host)
    monkeypatch.setenv("CIM_SMTP_PORT", str(mailbox.port))
    monkeypatch.setenv("CIM_WEBHOOK_HMAC_SECRET", TEST_WEBHOOK_SECRET)
    monkeypatch.setenv("CIM_INTERNAL_SERVICE_BEARER_TOKENS", TEST_SERVICE_TOKEN)
    token_manager.reload_from_env()

    # Seed departments, users, and one assigned incident
    with SessionFactory() as db:
        dept_it = Department(id=uuid.uuid4(), name="IT/Security", is_active=True)
        dept_other = Department(id=uuid.uuid4(), name="Cơ sở vật chất", is_active=True)
        db.add_all([dept_it, dept_other])
        db.flush()

        reporter = User(
            id=uuid.uuid4(),
            email="reporter.nc10@demo.invalid",
            display_name="NC10 Reporter",
            password_hash="argon2-placeholder",
            role="reporter",
            department_id=None,
            is_active=True,
        )
        handler = User(
            id=uuid.uuid4(),
            email="handler.nc10@demo.invalid",
            display_name="NC10 Handler",
            password_hash="argon2-placeholder",
            role="handler",
            department_id=dept_it.id,
            is_active=True,
        )
        manager = User(
            id=uuid.uuid4(),
            email="manager.nc10@demo.invalid",
            display_name="NC10 Manager",
            password_hash="argon2-placeholder",
            role="department_manager",
            department_id=dept_it.id,
            is_active=True,
        )
        outsider = User(
            id=uuid.uuid4(),
            email="outsider.nc10@demo.invalid",
            display_name="NC10 Outsider",
            password_hash="argon2-placeholder",
            role="handler",
            department_id=dept_other.id,
            is_active=True,
        )
        db.add_all([reporter, handler, manager, outsider])
        db.flush()

        incident = Incident(
            id=uuid.uuid4(),
            reporter_id=reporter.id,
            category="phishing",
            title="Phishing email alert",
            description="Sensitive private details that must never leak to email or inbox",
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

        seed = {
            "dept_it": dept_it,
            "dept_other": dept_other,
            "reporter": reporter,
            "handler": handler,
            "manager": manager,
            "outsider": outsider,
            "incident": incident,
        }

    active_user_holder: dict[str, User] = {"user": seed["reporter"]}

    app = FastAPI()
    app.include_router(automation_router)

    def _override_db():
        db = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    def _override_current_user() -> User:
        with SessionFactory() as db:
            live = db.get(User, active_user_holder["user"].id)
            assert live is not None
            return live

    def _override_principal() -> Principal:
        user = _override_current_user()
        return Principal(
            user_id=str(user.id),
            role=user.role,
            department_id=str(user.department_id) if user.department_id else None,
        )

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_optional_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_current_user
    app.dependency_overrides[get_principal] = _override_principal

    client = TestClient(app)
    webhook = LocalEventProcessorWebhook(client, TEST_SERVICE_TOKEN)
    webhook.start()

    try:
        yield {
            "session_factory": SessionFactory,
            "client": client,
            "mailbox": mailbox,
            "webhook": webhook,
            "seed": seed,
            "set_user": lambda u: active_user_holder.__setitem__("user", u),
        }
    finally:
        webhook.stop()
        mailbox.stop()
        engine.dispose()


# ---------------------------------------------------------------------------
# 1. End-to-End Real SMTP Test Mailbox Verification for New Events
# ---------------------------------------------------------------------------


def test_nc10_new_events_end_to_end_real_smtp_mailbox_and_no_duplicates(nc10_env):
    """Prove event + execution + notification + real SMTP mailbox + inbox for new events."""
    SessionFactory = nc10_env["session_factory"]
    mailbox: LocalSmtpMailboxServer = nc10_env["mailbox"]
    webhook: LocalEventProcessorWebhook = nc10_env["webhook"]
    seed = nc10_env["seed"]

    incident: Incident = seed["incident"]
    reporter: User = seed["reporter"]
    handler: User = seed["handler"]

    scenarios = [
        (
            EventType.INFORMATION_REQUESTED,
            {"actor_id": str(handler.id)},
            reporter.email,
            f"/incidents/{incident.id}",
            NotificationKind.INFORMATION_REQUESTED.value,
        ),
        (
            EventType.INFORMATION_REPLIED,
            {"actor_id": str(reporter.id)},
            handler.email,
            f"/staff/incidents/{incident.id}",
            NotificationKind.INFORMATION_REPLIED.value,
        ),
        (
            EventType.RESOLUTION_FEEDBACK,
            {"actor_id": str(reporter.id)},
            handler.email,
            f"/staff/incidents/{incident.id}",
            NotificationKind.RESOLUTION_FEEDBACK.value,
        ),
        (
            EventType.INCIDENT_COMMENTED,
            {"visibility": "public", "author_role": "handler", "actor_id": str(handler.id)},
            reporter.email,
            f"/incidents/{incident.id}",
            NotificationKind.PUBLIC_COMMENT_ADDED.value,
        ),
        (
            EventType.INCIDENT_SUPPLEMENTED,
            {"actor_id": str(reporter.id)},
            handler.email,
            f"/staff/incidents/{incident.id}",
            NotificationKind.INCIDENT_SUPPLEMENTED.value,
        ),
        (
            EventType.INCIDENT_STATE_CHANGED,
            {"public_state": "in_progress"},
            reporter.email,
            f"/incidents/{incident.id}",
            NotificationKind.PUBLIC_STATE_UPDATED.value,
        ),
    ]

    dispatcher = WebhookDispatcher(url=webhook.url, secret=TEST_WEBHOOK_SECRET)
    worker = OutboxWorkerStub(
        session_factory=SessionFactory,
        dispatcher=dispatcher,
        batch_size=20,
    )

    published_events: list[uuid.UUID] = []
    with SessionFactory() as db:
        pub = OutboxEventPublisher(db)
        for ev_type, extra_payload, _, _, _ in scenarios:
            env = pub.create_and_publish(
                event_type=ev_type,
                incident_id=incident.id,
                request_id=uuid.uuid4(),
            )
            db.flush()
            record = db.get(OutboxEvent, env.event_id)
            assert record is not None
            record.payload = {**(record.payload or {}), **extra_payload}
            published_events.append(env.event_id)
        db.commit()

    # Dispatch all events through Worker -> Signed Webhook -> Backend -> Real SMTP Mailbox
    counts = worker.run_once()
    assert counts["claimed"] == len(scenarios)
    assert counts["processed"] == len(scenarios)
    assert counts["failed"] == 0
    assert counts["dead_lettered"] == 0

    # Verify real SMTP mailbox captured exactly 1 email per event, right recipient, safe link
    assert len(mailbox.messages) == len(scenarios)
    assert len(webhook.executions) == len(scenarios)

    with SessionFactory() as db:
        for idx, (ev_id, (_, _, expected_to, expected_link, expected_kind)) in enumerate(
            zip(published_events, scenarios, strict=True)
        ):
            ev = db.get(OutboxEvent, ev_id)
            assert ev is not None and ev.status == "done"

            notif = db.scalar(select(Notification).where(Notification.event_id == ev_id))
            assert notif is not None
            assert notif.status == "sent"
            assert notif.kind == expected_kind
            assert notif.provider_message_id

            mail = mailbox.messages[idx]
            assert expected_to in mail.rcpt_to
            assert mail.to_header == expected_to
            assert expected_link in mail.body_text
            assert mail.message_id == notif.provider_message_id
            # Private incident description must NEVER leak
            assert "Sensitive private details" not in mail.body_text

            inbox_row = db.scalar(
                select(InboxNotification).where(InboxNotification.event_id == ev_id)
            )
            assert inbox_row is not None
            assert inbox_row.deep_link == expected_link

            # Verify execution run_id exists
            assert webhook.executions[idx]["run_id"].startswith("n8n-exec-")
            assert webhook.executions[idx]["duplicate"] is False

    # Replay the first event directly to webhook -> must be detected as duplicate, 0 new emails
    with SessionFactory() as db:
        first_ev = db.get(OutboxEvent, published_events[0])
        assert first_ev is not None
        replay_res = dispatcher.dispatch(first_ev)
        assert replay_res.success is True

    assert webhook.executions[-1]["duplicate"] is True
    assert len(mailbox.messages) == len(scenarios)  # No duplicate email!


def test_nc10_internal_comment_never_emails_reporter(nc10_env):
    """Internal comment must NOT send any email to reporter (or leak internal text)."""
    SessionFactory = nc10_env["session_factory"]
    mailbox: LocalSmtpMailboxServer = nc10_env["mailbox"]
    webhook: LocalEventProcessorWebhook = nc10_env["webhook"]
    seed = nc10_env["seed"]

    with SessionFactory() as db:
        pub = OutboxEventPublisher(db)
        env = pub.create_and_publish(
            event_type=EventType.INCIDENT_COMMENTED,
            incident_id=seed["incident"].id,
            request_id=uuid.uuid4(),
        )
        db.flush()
        record = db.get(OutboxEvent, env.event_id)
        assert record is not None
        record.payload = {
            **(record.payload or {}),
            "visibility": "internal",
            "author_role": "department_manager",
            "actor_id": str(seed["manager"].id),
        }
        db.commit()

    worker = OutboxWorkerStub(
        session_factory=SessionFactory,
        dispatcher=WebhookDispatcher(url=webhook.url, secret=TEST_WEBHOOK_SECRET),
    )
    counts = worker.run_once()
    assert counts["processed"] == 1
    assert len(mailbox.messages) == 0  # Zero emails sent for internal note

    with SessionFactory() as db:
        inbox_items = list(
            db.scalars(
                select(InboxNotification).where(InboxNotification.event_id == env.event_id)
            ).all()
        )
        assert len(inbox_items) == 1
        assert inbox_items[0].recipient_user_id == seed["handler"].id
        assert inbox_items[0].deep_link == f"/staff/incidents/{seed['incident'].id}"


# ---------------------------------------------------------------------------
# 2. Inbox / Deep Link / Permission Enforcement
# ---------------------------------------------------------------------------


def test_nc10_inbox_link_and_permission_enforcement(nc10_env):
    """Verify personal inbox scoping, deep links, read decoupling, and live policy re-check."""
    SessionFactory = nc10_env["session_factory"]
    client: TestClient = nc10_env["client"]
    set_user = nc10_env["set_user"]
    seed = nc10_env["seed"]

    reporter: User = seed["reporter"]
    handler: User = seed["handler"]
    outsider: User = seed["outsider"]
    incident: Incident = seed["incident"]

    event_id = uuid.uuid4()
    with SessionFactory() as db:
        InboxService(db).materialize_for_incident(
            event_id=event_id,
            event_type=EventType.INFORMATION_REQUESTED,
            incident=incident,
            occurred_at=datetime.now(UTC),
            metadata={"actor_id": str(handler.id)},
        )
        db.commit()

    # Reporter sees 1 unread inbox item and can open its public deep link
    set_user(reporter)
    list_resp = client.get("/api/v1/inbox")
    assert list_resp.status_code == 200
    body = list_resp.json()
    assert body["unread_count"] == 1
    item = body["items"][0]
    assert item["deep_link"] == f"/incidents/{incident.id}"

    open_resp = client.get(f"/api/v1/inbox/{item['id']}/open")
    assert open_resp.status_code == 200
    assert open_resp.json()["can_access"] is True
    assert open_resp.json()["deep_link"] == f"/incidents/{incident.id}"

    # Handler & outsider CANNOT access or mark-read reporter's inbox item
    for unauthorized in (handler, outsider):
        set_user(unauthorized)
        assert client.get(f"/api/v1/inbox/{item['id']}").status_code == 404
        assert client.get(f"/api/v1/inbox/{item['id']}/open").status_code == 404
        assert client.post(f"/api/v1/inbox/{item['id']}/read").status_code == 404

    # Reporter marks read -> unread count drops to 0
    set_user(reporter)
    read_resp = client.post(f"/api/v1/inbox/{item['id']}/read")
    assert read_resp.status_code == 200
    assert read_resp.json()["is_read"] is True
    assert client.get("/api/v1/inbox/unread-count").json()["unread_count"] == 0

    # Live permission revocation check: handler gets staff item, then moves to another dept
    staff_event_id = uuid.uuid4()
    with SessionFactory() as db:
        InboxService(db).materialize_for_incident(
            event_id=staff_event_id,
            event_type=EventType.INFORMATION_REPLIED,
            incident=incident,
            occurred_at=datetime.now(UTC),
            metadata={"actor_id": str(reporter.id)},
        )
        db.commit()

    set_user(handler)
    staff_item = client.get("/api/v1/inbox").json()["items"][0]
    assert client.get(f"/api/v1/inbox/{staff_item['id']}/open").status_code == 200

    # Revoke handler's access by reassigning incident & moving handler to another dept
    with SessionFactory() as db:
        live_inc = db.get(Incident, incident.id)
        live_handler = db.get(User, handler.id)
        assert live_inc is not None and live_handler is not None
        live_inc.assigned_handler_id = None
        live_handler.department_id = seed["dept_other"].id
        db.commit()

    assert client.get(f"/api/v1/inbox/{staff_item['id']}/open").status_code == 404


# ---------------------------------------------------------------------------
# 3. Resilience: n8n Down, Restart, Retry, Dead-Letter, Uncertain No-Blind-Retry
# ---------------------------------------------------------------------------


def test_nc10_n8n_down_restart_retry_and_recovery(nc10_env):
    """n8n goes down -> worker backs off -> n8n restarts -> worker delivers cleanly."""
    SessionFactory = nc10_env["session_factory"]
    mailbox: LocalSmtpMailboxServer = nc10_env["mailbox"]
    webhook: LocalEventProcessorWebhook = nc10_env["webhook"]
    seed = nc10_env["seed"]

    # Remember port and stop n8n webhook to simulate outage
    port = int(webhook.url.rsplit(":", 1)[1].split("/")[0])
    webhook.stop()

    with SessionFactory() as db:
        pub = OutboxEventPublisher(db)
        env = pub.create_and_publish(
            event_type=EventType.INFORMATION_REQUESTED,
            incident_id=seed["incident"].id,
            request_id=uuid.uuid4(),
        )
        db.commit()

    dispatcher = WebhookDispatcher(
        url=f"http://127.0.0.1:{port}/webhook/events",
        secret=TEST_WEBHOOK_SECRET,
        timeout_seconds=2.0,
    )
    worker = OutboxWorkerStub(
        session_factory=SessionFactory,
        dispatcher=dispatcher,
        backoff_base_seconds=1,
    )

    # Cycle 1 while n8n is down -> retryable failure, status stays pending
    counts_down = worker.run_once()
    assert counts_down["failed"] == 1
    assert counts_down["dead_lettered"] == 0
    assert len(mailbox.messages) == 0

    with SessionFactory() as db:
        ev = db.get(OutboxEvent, env.event_id)
        assert ev is not None
        assert ev.status == "pending"
        assert ev.attempt_count == 1
        # Make ready immediately for test after n8n restarts
        ev.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()

    # Bring n8n back up on the same port -> worker delivers cleanly
    webhook.start(port=port)
    counts_up = worker.run_once()
    assert counts_up["processed"] == 1
    assert len(mailbox.messages) == 1

    with SessionFactory() as db:
        ev = db.get(OutboxEvent, env.event_id)
        assert ev is not None and ev.status == "done"


def test_nc10_dead_letter_and_admin_retry_with_reason(nc10_env):
    """Unrecoverable 4xx sends event to DLQ; admin retry with reason recovers it."""
    SessionFactory = nc10_env["session_factory"]
    client: TestClient = nc10_env["client"]
    mailbox: LocalSmtpMailboxServer = nc10_env["mailbox"]
    webhook: LocalEventProcessorWebhook = nc10_env["webhook"]
    seed = nc10_env["seed"]

    with SessionFactory() as db:
        pub = OutboxEventPublisher(db)
        env = pub.create_and_publish(
            event_type=EventType.INCIDENT_SUPPLEMENTED,
            incident_id=seed["incident"].id,
            request_id=uuid.uuid4(),
        )
        db.commit()

    webhook.force_status_code = 422
    worker = OutboxWorkerStub(
        session_factory=SessionFactory,
        dispatcher=WebhookDispatcher(url=webhook.url, secret=TEST_WEBHOOK_SECRET),
    )

    counts = worker.run_once()
    assert counts["dead_lettered"] == 1

    headers = {"Authorization": f"Bearer {TEST_SERVICE_TOKEN}"}
    failed_list = client.get("/internal/events/failed", headers=headers)
    assert failed_list.status_code == 200
    assert any(item["event_id"] == str(env.event_id) for item in failed_list.json()["items"])

    # Admin retry without reason must fail validation (422)
    bad_retry = client.post(f"/internal/events/{env.event_id}/retry", json={}, headers=headers)
    assert bad_retry.status_code == 422

    # Fix webhook and retry with explicit audit reason
    webhook.force_status_code = None
    good_retry = client.post(
        f"/internal/events/{env.event_id}/retry",
        json={"reason": "Fixed payload validation issue on n8n"},
        headers=headers,
    )
    assert good_retry.status_code == 202
    assert good_retry.json()["status"] == "pending"

    counts_after = worker.run_once()
    assert counts_after["processed"] == 1
    assert len(mailbox.messages) == 1


def test_nc10_real_smtp_uncertain_never_blind_retried(nc10_env):
    """Real SMTP drop mid-DATA records uncertain; automatic replay MUST NOT resend."""
    SessionFactory = nc10_env["session_factory"]
    client: TestClient = nc10_env["client"]
    mailbox: LocalSmtpMailboxServer = nc10_env["mailbox"]
    seed = nc10_env["seed"]

    incident: Incident = seed["incident"]
    reporter: User = seed["reporter"]

    # Force real SMTP socket drop after DATA -> SmtpTestEmailSender returns uncertain
    mailbox.mode = "drop_on_data"
    event_id = uuid.uuid4()
    email_obj = build_information_requested_notification(
        incident_id=incident.id,
        reporter_user_id=reporter.id,
        reporter_email=reporter.email,
    )

    with SessionFactory() as db:
        notif, res, newly_sent = dispatch_notification_task(db, event_id, email_obj)
        db.commit()
        assert notif.status == "uncertain"
        assert res.status == "uncertain"
        assert newly_sent is True
        notif_id = notif.id

    connections_after_first = mailbox.connection_count
    assert connections_after_first == 1

    # Restore SMTP server to healthy and replay automatic dispatch -> MUST NOT resend!
    mailbox.mode = "ok"
    with SessionFactory() as db:
        notif2, res2, newly_sent2 = dispatch_notification_task(db, event_id, email_obj)
        assert notif2.id == notif_id
        assert notif2.status == "uncertain"
        assert res2.status == "uncertain"
        assert newly_sent2 is False
    assert mailbox.connection_count == connections_after_first
    assert len(mailbox.messages) == 0

    # Summary API reports 1 uncertain notification
    headers = {"Authorization": f"Bearer {TEST_SERVICE_TOKEN}"}
    summary = client.get("/internal/dead-letter/summary", headers=headers).json()
    assert summary["uncertain_notifications_count"] == 1

    # Only explicit Admin retry with reason re-queues uncertain -> pending
    retry_resp = client.post(
        f"/internal/notifications/{notif_id}/retry",
        json={"reason": "Confirmed with reporter mailbox that email was not received"},
        headers=headers,
    )
    assert retry_resp.status_code == 202
    assert retry_resp.json()["status"] == "pending"


# ---------------------------------------------------------------------------
# 4. Supervised Worker Restart & Heartbeat Healthcheck
# ---------------------------------------------------------------------------


def test_nc10_supervised_worker_restarts_and_heartbeat_healthcheck(tmp_path: Path):
    """Supervised worker auto-restarts on unexpected crash and writes fresh heartbeat."""
    hb_file = tmp_path / "worker-heartbeat.json"
    settings = OutboxSettings(
        webhook_url="http://127.0.0.1:5678/webhook/events",
        poll_interval_seconds=0.01,
        heartbeat_path=str(hb_file),
        heartbeat_max_age_seconds=30.0,
        supervisor_max_restarts=3,
        supervisor_restart_backoff_seconds=0.01,
    )

    attempts = {"count": 0}
    healthy_during_run = {"value": False}

    class FakeSupervisedWorker:
        def __init__(self) -> None:
            self.worker_id = "supervised-test-worker"
            self.heartbeat_path = hb_file

        def write_heartbeat(
            self,
            *,
            status: str = "running",
            restarts: int | None = None,
            last_error: str | None = None,
        ) -> dict[str, object]:
            payload = {
                "worker_id": self.worker_id,
                "pid": 12345,
                "status": status,
                "last_heartbeat_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "restarts": restarts or 0,
                "cycles": 1,
                "processed": 0,
                "last_error": last_error,
            }
            hb_file.write_text(json.dumps(payload), encoding="utf-8")
            return payload

        def run_forever(self, **_kwargs: Any) -> None:
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise RuntimeError("Simulated unexpected worker crash")
            healthy, info = check_worker_heartbeat(hb_file, max_age_seconds=30.0)
            healthy_during_run["value"] = healthy and info["restarts"] == 1
            self.write_heartbeat(status="stopped", restarts=1)

    rc = run_supervised(
        settings,
        max_cycles=1,
        worker_builder=lambda _s: FakeSupervisedWorker(),
        sleep=lambda _sec: None,
    )
    assert rc == 0
    assert attempts["count"] == 2
    assert healthy_during_run["value"] is True

    # After clean stop, healthcheck reports not running (healthy=False)
    healthy_after, info_after = check_worker_heartbeat(hb_file, max_age_seconds=30.0)
    assert healthy_after is False
    assert info_after["status"] == "stopped"
