"""Storage for the current draft and explicit information requests."""

from datetime import datetime
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class IncidentDraft(Base):
    __tablename__ = "incident_drafts"

    owner_id: Mapped[UUID] = mapped_column(sa.ForeignKey("users.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(default=uuid4, unique=True)
    version: Mapped[int]
    updated_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSONB)


class InformationRequest(Base):
    __tablename__ = "incident_information_requests"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    incident_id: Mapped[UUID] = mapped_column(sa.ForeignKey("incidents.id"), index=True)
    prompt: Mapped[str] = mapped_column(sa.Text)
    requested_by: Mapped[UUID] = mapped_column(sa.ForeignKey("users.id"))
    requested_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    reply_text: Mapped[str | None] = mapped_column(sa.Text)
    replied_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))

    @property
    def status(self) -> str:
        return "answered" if self.replied_at is not None else "open"
