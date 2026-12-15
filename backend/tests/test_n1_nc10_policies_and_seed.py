"""N1-NC10 tests: DraftPolicy, InboxPolicy, user patch extensions, and extension seed."""

from uuid import uuid4

from sqlalchemy import select

from app.admin.models import IncidentCategory, Location
from app.auth.policy import DraftPolicy, InboxPolicy, Principal
from app.auth.seed_demo import DEMO_DEPARTMENTS, seed_demo
from app.auth.seed_extension import EXTENSION_HANDLERS, seed_extension
from app.models import User


def test_draft_policy_is_strictly_owner_only():
    policy = DraftPolicy()
    owner_id = uuid4()
    other_reporter = Principal(str(uuid4()), "reporter", None)
    manager = Principal(str(uuid4()), "department_manager", str(uuid4()))
    admin = Principal(str(uuid4()), "administrator", None)
    owner = Principal(str(owner_id), "reporter", None)

    for action in ("view", "edit", "submit", "delete"):
        assert policy.evaluate(owner, owner_id, action).allowed is True
        assert policy.evaluate(other_reporter, owner_id, action).http_status == 404
        assert policy.evaluate(manager, owner_id, action).http_status == 404
        assert policy.evaluate(admin, owner_id, action).http_status == 404

    assert policy.evaluate(owner, owner_id, "unknown_action").http_status == 403


def test_inbox_policy_is_strictly_recipient_only():
    policy = InboxPolicy()
    recipient_id = uuid4()
    recipient = Principal(str(recipient_id), "handler", str(uuid4()))
    other_user = Principal(str(uuid4()), "administrator", None)

    for action in ("view", "mark_read"):
        assert policy.evaluate(recipient, recipient_id, action).allowed is True
        assert policy.evaluate(other_user, recipient_id, action).http_status == 404

    assert policy.evaluate(recipient, recipient_id, "delete").http_status == 403


def test_extension_seed_provides_handlers_for_all_departments_and_catalog(db_session):
    demo_passwords = {
        "CIM_DEMO_REPORTER_PASSWORD": "Demo-reporter-pass-2026!",
        "CIM_DEMO_HANDLER_PASSWORD": "Demo-handler-pass-2026!",
        "CIM_DEMO_MANAGER_PASSWORD": "Demo-manager-pass-2026!",
        "CIM_DEMO_ADMIN_PASSWORD": "Demo-admin-pass-2026!",
        "CIM_DEMO_TRIAGE_MANAGER_PASSWORD": "Demo-triage-pass-2026!",
    }
    seed_demo(db_session, demo_passwords)
    counts = seed_extension(db_session, "Extension-handler-pass-2026!")
    assert counts["categories"] == 8
    assert counts["locations"] == 8
    assert counts["handlers"] == len(EXTENSION_HANDLERS)

    # Idempotent rerun creates nothing new
    assert seed_extension(db_session, "Extension-handler-pass-2026!") == {
        "categories": 0,
        "locations": 0,
        "handlers": 0,
    }

    # Every demo department now has at least one active handler for assignment testing
    for dept_id, dept_name in DEMO_DEPARTMENTS:
        handler = db_session.scalar(
            select(User).where(
                User.department_id == dept_id,
                User.role == "handler",
                User.is_active.is_(True),
            )
        )
        assert handler is not None, f"Missing active handler for department {dept_name}"

    assert len(db_session.scalars(select(IncidentCategory)).all()) >= 8
    assert len(db_session.scalars(select(Location)).all()) >= 8
