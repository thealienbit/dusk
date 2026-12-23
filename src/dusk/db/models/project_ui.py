"""A project's own state: its active mode and its active agent tab."""

from __future__ import annotations

from sqlalchemy import CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base

MODES = ("docs", "code", "runtime", "diagrams")


class ProjectUi(Base):
    __tablename__ = "project_ui"
    __table_args__ = (
        CheckConstraint(
            "active_mode IS NULL OR active_mode IN ('docs', 'code', 'runtime', 'diagrams')",
            name="active_mode",
        ),
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    active_mode: Mapped[str | None]
    # The saved session record of the active agent tab; cleared if the record is deleted.
    active_agent_session_id: Mapped[str | None] = mapped_column(
        ForeignKey("agent_sessions.id", ondelete="SET NULL")
    )
