"""PostgreSQL concurrency checks for N4 commands (W7).

SQLite tests prove the conditional UPDATE mechanism; only real PostgreSQL
proves two concurrent transactions cannot both commit the same version.
Requires TEST_DATABASE_URL pointing at campus_incident_test (see
docs/development.md). Each test seeds its own incident and deletes it after.
"""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app.auth.policy import Principal
from app.automation.models import OutboxEvent
from app.comments.contracts import CommentRequest
from app.comments.models import Comment
from app.comments.service import CommentService
from app.incidents.models import Incident
from app.models import Department, User
from app.sla.models import Escalation
from app.sla.service import SlaEscalationService
from app.workflow.contracts import (
    AcknowledgeRequest,
    AssignRequest,
    DispositionRequest,
    PriorityChangeRequest,
    TransitionRequest,
    WorkflowViolation,
)
from app.workflow.models import Assignment, AuditLog, StatusHistory
from app.workflow.service import (
    AcknowledgmentService,
    AssignmentService,
    DispositionService,
    PriorityChangeService,
    TransitionService,
)

NOW = datetime(2026, 11, 21, 16, 0, tzinfo=UTC)


@pytest.fixture
def pg_case(test_engine):
    """Seed one incident plus users on PostgreSQL; delete everything after."""
    factory = sessionmaker(bind=test_engine)
    suffix = uuid4().hex[:8]
    current, target = uuid4(), uuid4()
    users: dict[str, Principal] = {}
    incident_id = uuid4()
    with factory() as session:
        session.add_all(
            [
                Department(id=current, name=f"Source-{suffix}"),
                Department(id=target, name=f"Target-{suffix}"),
            ]
        )
        session.flush()
        for name, role, department in [
            ("reporter", "reporter", None),
            ("handler", "handler", current),
            ("target_handler", "handler", target),
            ("manager", "department_manager", current),
            ("admin", "administrator", None),
        ]:
            user_id = uuid4()
            session.add(
                User(
                    id=user_id,
                    email=f"{user_id}@example.com",
                    display_name=name,
                    password_hash="test-only",
                    role=role,
                    department_id=department,
                    is_active=True,
                )
            )
            users[name] = Principal(str(user_id), role, str(department) if department else None)
        session.flush()
        session.add(
            Incident(
                id=incident_id,
                reporter_id=UUID(users["reporter"].user_id),
                category="water_leak",
                title="Water leak",
                description="Water leaking near classroom door",
                building="A",
                answers={},
                department_id=current,
                assigned_handler_id=UUID(users["handler"].user_id),
                status="reported",
                version=1,
                priority="p1",
                acknowledgment_deadline_at=NOW + timedelta(minutes=15),
            )
        )
        session.commit()
    case = SimpleNamespace(
        factory=factory,
        incident_id=incident_id,
        users=users,
        current=current,
        target=target,
    )
    yield case
    with factory() as session:
        session.execute(sa.delete(StatusHistory).where(StatusHistory.incident_id == incident_id))
        session.execute(sa.delete(AuditLog).where(AuditLog.incident_id == incident_id))
        session.execute(sa.delete(Assignment).where(Assignment.incident_id == incident_id))
        session.execute(sa.delete(Comment).where(Comment.incident_id == incident_id))
        session.execute(sa.delete(OutboxEvent).where(OutboxEvent.incident_id == incident_id))
        session.execute(sa.delete(Escalation).where(Escalation.incident_id == incident_id))
        session.execute(sa.delete(Incident).where(Incident.id == incident_id))
        session.execute(
            sa.delete(User).where(User.id.in_([UUID(p.user_id) for p in users.values()]))
        )
        session.execute(sa.delete(Department).where(Department.id.in_([current, target])))
        session.commit()


def set_status(case, status, **extra):
    with case.factory() as session:
        incident = session.get(Incident, case.incident_id)
        incident.status = status
        for key, value in extra.items():
            setattr(incident, key, value)
        session.commit()


def run_concurrent(case, calls):
    """Run each call in its own thread and session; return (ok, conflicts)."""
    barrier = threading.Barrier(len(calls))
    results = []

    def worker(call):
        session = case.factory()
        try:
            barrier.wait(timeout=30)
            result = call(session)
            session.commit()
            results.append(("ok", result))
        except WorkflowViolation as error:
            session.rollback()
            results.append(("conflict", error.code))
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futures = [pool.submit(worker, call) for call in calls]
        for future in futures:
            future.result(timeout=30)
    ok = [result for kind, result in results if kind == "ok"]
    conflicts = [code for kind, code in results if kind == "conflict"]
    return ok, conflicts


def final_state(case):
    with case.factory() as session:
        incident = session.get(Incident, case.incident_id)
        history = session.scalar(
            sa.select(sa.func.count())
            .select_from(StatusHistory)
            .where(StatusHistory.incident_id == case.incident_id)
        )
        audit = session.scalar(
            sa.select(sa.func.count())
            .select_from(AuditLog)
            .where(AuditLog.incident_id == case.incident_id)
        )
        return incident, history, audit


def test_concurrent_resolve_only_one_wins(pg_case):
    set_status(pg_case, "in_progress", acknowledged_at=NOW - timedelta(minutes=5))

    def resolve(session):
        return TransitionService(session).transition(
            pg_case.users["handler"],
            pg_case.incident_id,
            TransitionRequest(target_status="resolved", expected_version=1, resolution="Fixed"),
            request_id=uuid4(),
        )

    ok, conflicts = run_concurrent(pg_case, [resolve, resolve])
    assert len(ok) == 1
    assert conflicts == ["version_conflict"]
    incident, history, audit = final_state(pg_case)
    assert incident.status == "resolved"
    assert incident.version == 2
    assert (history, audit) == (1, 1)


def test_concurrent_acknowledge_only_one_wins(pg_case):
    set_status(pg_case, "assigned")

    def acknowledge(session):
        return AcknowledgmentService(session).acknowledge(
            pg_case.users["handler"],
            pg_case.incident_id,
            AcknowledgeRequest(expected_version=1),
            request_id=uuid4(),
        )

    ok, conflicts = run_concurrent(pg_case, [acknowledge, acknowledge])
    assert len(ok) == 1
    assert conflicts == ["version_conflict"]
    incident, history, audit = final_state(pg_case)
    assert incident.status == "in_progress"
    assert incident.version == 2
    assert incident.acknowledged_at is not None
    assert (history, audit) == (1, 1)


def test_concurrent_disposition_only_one_wins(pg_case):
    set_status(pg_case, "in_progress", acknowledged_at=NOW - timedelta(minutes=5))

    def dispose(session):
        return DispositionService(session).disposition(
            pg_case.users["manager"],
            pg_case.incident_id,
            DispositionRequest(kind="invalid", reason="Not a real incident", expected_version=1),
            request_id=uuid4(),
        )

    ok, conflicts = run_concurrent(pg_case, [dispose, dispose])
    assert len(ok) == 1
    assert conflicts == ["version_conflict"]
    incident, history, audit = final_state(pg_case)
    assert incident.status == "closed"
    assert incident.version == 2
    assert (history, audit) == (1, 1)


def test_concurrent_assign_only_one_wins(pg_case):
    # An administrator keeps record access after the department changes, so
    # the losing request can be checked specifically for a stale version.
    def assign(session):
        return AssignmentService(session).assign(
            pg_case.users["admin"],
            pg_case.incident_id,
            AssignRequest(
                department_id=pg_case.target,
                handler_id=UUID(pg_case.users["target_handler"].user_id),
                reason="Move to target team",
                expected_version=1,
            ),
            request_id=uuid4(),
        )

    ok, conflicts = run_concurrent(pg_case, [assign, assign])
    assert len(ok) == 1
    assert conflicts == ["version_conflict"]
    incident, history, audit = final_state(pg_case)
    assert incident.status == "assigned"
    assert incident.version == 2
    assert incident.department_id == pg_case.target
    assert (history, audit) == (1, 1)


def test_concurrent_comment_only_one_wins(pg_case):
    set_status(pg_case, "in_progress", acknowledged_at=NOW - timedelta(minutes=5))

    def comment(session):
        return CommentService(session).create(
            pg_case.users["handler"],
            pg_case.incident_id,
            CommentRequest(body="Looking into it", visibility="public", expected_version=1),
            request_id=uuid4(),
        )

    ok, conflicts = run_concurrent(pg_case, [comment, comment])
    assert len(ok) == 1
    assert conflicts == ["version_conflict"]
    incident, history, audit = final_state(pg_case)
    assert incident.version == 2
    assert (history, audit) == (0, 1)


def test_concurrent_mixed_commands_second_sees_new_version(pg_case):
    # Different commands racing on the same version: the version gate, not the
    # command type, decides the loser.
    set_status(pg_case, "in_progress", acknowledged_at=NOW - timedelta(minutes=5))

    def resolve(session):
        return TransitionService(session).transition(
            pg_case.users["handler"],
            pg_case.incident_id,
            TransitionRequest(target_status="resolved", expected_version=1, resolution="Fixed"),
            request_id=uuid4(),
        )

    def dispose(session):
        return DispositionService(session).disposition(
            pg_case.users["manager"],
            pg_case.incident_id,
            DispositionRequest(kind="invalid", reason="Not a real incident", expected_version=1),
            request_id=uuid4(),
        )

    ok, conflicts = run_concurrent(pg_case, [resolve, dispose])
    assert len(ok) == 1
    assert conflicts == ["version_conflict"]
    incident, history, audit = final_state(pg_case)
    assert incident.status in {"resolved", "closed"}
    assert incident.version == 2
    assert (history, audit) == (1, 1)


def test_concurrent_sla_jobs_create_only_one_escalation(pg_case):
    """Two scheduler workers must not create duplicate escalation rows/events."""
    set_status(
        pg_case,
        "assigned",
        acknowledged_at=None,
        acknowledgment_deadline_at=NOW - timedelta(minutes=1),
    )

    def run_sla(session):
        return SlaEscalationService(session).check(now=NOW)

    ok, conflicts = run_concurrent(pg_case, [run_sla, run_sla])
    assert len(ok) == 2
    assert conflicts == []
    assert sum(created for _checked, created in ok) == 1

    with pg_case.factory() as session:
        escalation_count = session.scalar(
            sa.select(sa.func.count())
            .select_from(Escalation)
            .where(Escalation.incident_id == pg_case.incident_id)
        )
        event_count = session.scalar(
            sa.select(sa.func.count())
            .select_from(OutboxEvent)
            .where(OutboxEvent.incident_id == pg_case.incident_id)
        )
        incident = session.get(Incident, pg_case.incident_id)
        assert escalation_count == 1
        assert event_count == 1
        assert incident.escalation_level == 1


def test_acknowledgment_racing_sla_job_never_duplicates_escalation(pg_case):
    """Whichever transaction obtains the incident row first wins the SLA race."""
    set_status(
        pg_case,
        "assigned",
        acknowledged_at=None,
        acknowledgment_deadline_at=NOW - timedelta(minutes=1),
    )

    def acknowledge(session):
        return AcknowledgmentService(session).acknowledge(
            pg_case.users["handler"],
            pg_case.incident_id,
            AcknowledgeRequest(expected_version=1),
            request_id=uuid4(),
        )

    def run_sla(session):
        return SlaEscalationService(session).check(now=NOW)

    ok, conflicts = run_concurrent(pg_case, [acknowledge, run_sla])
    assert len(ok) == 2
    assert conflicts == []

    with pg_case.factory() as session:
        incident = session.get(Incident, pg_case.incident_id)
        escalation_count = session.scalar(
            sa.select(sa.func.count())
            .select_from(Escalation)
            .where(Escalation.incident_id == pg_case.incident_id)
        )
        assert incident.acknowledged_at is not None
        assert escalation_count in (0, 1)
        assert incident.escalation_level == escalation_count


def run_in_lock_order(case, first, second):
    """Hold the first transaction's row lock while starting the second command."""
    first_locked = threading.Event()
    second_started = threading.Event()
    release = threading.Event()

    def run_first():
        with case.factory() as session:
            result = first(session)
            first_locked.set()
            assert release.wait(10), "First transaction was not released"
            session.commit()
            return result

    def run_second():
        assert first_locked.wait(10), "First command did not obtain its lock"
        with case.factory() as session:
            second_started.set()
            result = second(session)
            session.commit()
            return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        leading = pool.submit(run_first)
        trailing = pool.submit(run_second)
        try:
            assert second_started.wait(10), "Second transaction did not start"
        finally:
            release.set()
        return leading.result(timeout=15), trailing.result(timeout=15)


@pytest.mark.parametrize("first_action", ["acknowledge", "sla"])
def test_t12_each_postgres_commit_order(pg_case, first_action):
    set_status(
        pg_case,
        "assigned",
        acknowledged_at=None,
        acknowledgment_deadline_at=NOW - timedelta(minutes=1),
    )

    def acknowledge(session):
        return AcknowledgmentService(session).acknowledge(
            pg_case.users["handler"],
            pg_case.incident_id,
            AcknowledgeRequest(expected_version=1),
            request_id=uuid4(),
        )

    def sla(session):
        return SlaEscalationService(session).check(now=NOW)

    commands = (acknowledge, sla) if first_action == "acknowledge" else (sla, acknowledge)
    run_in_lock_order(pg_case, *commands)
    with pg_case.factory() as session:
        incident = session.get(Incident, pg_case.incident_id)
        count = session.scalar(
            sa.select(sa.func.count())
            .select_from(Escalation)
            .where(Escalation.incident_id == incident.id)
        )
        assert incident.acknowledged_at is not None
        assert count == (0 if first_action == "acknowledge" else 1)
        assert SlaEscalationService(session).check(now=NOW)[1] == 0


@pytest.mark.parametrize("first_action", ["priority", "sla"])
def test_priority_change_racing_sla_preserves_old_escalation(pg_case, first_action):
    set_status(
        pg_case,
        "assigned",
        acknowledged_at=None,
        reported_at=NOW - timedelta(minutes=20),
        acknowledgment_deadline_at=NOW - timedelta(minutes=5),
    )

    def priority(session):
        return PriorityChangeService(session).change(
            pg_case.users["admin"],
            pg_case.incident_id,
            PriorityChangeRequest(expected_version=1, priority="p3", reason="Risk reassessed"),
            request_id=uuid4(),
        )

    def sla(session):
        return SlaEscalationService(session).check(now=NOW)

    commands = (priority, sla) if first_action == "priority" else (sla, priority)
    run_in_lock_order(pg_case, *commands)
    with pg_case.factory() as session:
        incident = session.get(Incident, pg_case.incident_id)
        records = session.scalars(
            sa.select(Escalation).where(Escalation.incident_id == incident.id)
        ).all()
        assert incident.priority == "p3"
        assert incident.acknowledgment_deadline_at == NOW + timedelta(hours=7, minutes=40)
        assert len(records) == (0 if first_action == "priority" else 1)
        if records:
            assert records[0].priority == "p1"
        assert SlaEscalationService(session).check(now=NOW)[1] == 0
