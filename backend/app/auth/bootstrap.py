"""Initialize the first administrator and required routing departments on a clean database."""

import argparse
import sys
from getpass import getpass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.admin.schemas import UserCreate
from app.auth.security import hash_password
from app.auth.seed_demo import DEMO_DEPARTMENTS
from app.db import SessionLocal
from app.models import Department, User


def bootstrap(session: Session, account: UserCreate) -> None:
    session.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
    if session.scalar(select(User.id).where(User.role == "administrator").limit(1)):
        raise ValueError("An administrator already exists; use the administration UI")
    if session.scalar(select(User.id).where(User.email == account.email)):
        raise ValueError("The email already belongs to an account")

    for department_id, name in DEMO_DEPARTMENTS:
        department = session.scalar(select(Department).where(Department.name == name))
        if department is None:
            session.add(Department(id=department_id, name=name))
        elif not department.is_active:
            raise ValueError(f"Required routing department is inactive: {name}")

    session.add(
        User(
            email=account.email,
            display_name=account.display_name,
            role="administrator",
            password_hash=hash_password(account.password),
            is_active=True,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--password-stdin", action="store_true")
    args = parser.parse_args()
    password = sys.stdin.readline().rstrip("\r\n") if args.password_stdin else getpass("Password: ")
    if not args.password_stdin and password != getpass("Confirm password: "):
        parser.error("Passwords do not match")
    try:
        account = UserCreate(
            email=args.email, display_name=args.name, role="administrator", password=password
        )
    except ValueError:
        parser.error("Enter a valid email, name and a password between 12 and 128 characters")
    if account.email.endswith("@demo.invalid"):
        parser.error("Use a real administrator email")
    try:
        with SessionLocal.begin() as session:
            bootstrap(session, account)
    except ValueError as exc:
        parser.error(str(exc))
    print("Administrator and required routing departments initialized")


if __name__ == "__main__":
    main()
