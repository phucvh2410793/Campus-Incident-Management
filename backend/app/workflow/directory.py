"""Minimal assignment directory scoped to the manager's department."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import get_db
from app.auth.policy import require_roles
from app.models import User

router = APIRouter(prefix="/api/v1/staff", tags=["assignment-directory"])


@router.get("/handlers")
def handlers(
    department_id: UUID,
    actor: Annotated[User, Depends(require_roles("administrator", "department_manager"))],
    db: Annotated[Session, Depends(get_db)],
):
    if actor.role != "administrator" and actor.department_id != department_id:
        raise HTTPException(status_code=403, detail="Department outside your scope")
    users = db.scalars(
        select(User)
        .where(
            User.role == "handler", User.is_active.is_(True), User.department_id == department_id
        )
        .order_by(User.display_name, User.id)
    ).all()
    return {
        "items": [
            {"id": str(u.id), "display_name": u.display_name, "department_id": str(u.department_id)}
            for u in users
        ]
    }
