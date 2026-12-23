"""Docs mode: the current page, and the back and forward history."""

from __future__ import annotations

from sqlalchemy import CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base

HISTORY_LIMIT = 50


class DocsState(Base):
    __tablename__ = "docs_state"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("project_ui.project_id", ondelete="CASCADE"), primary_key=True
    )
    current_page: Mapped[str | None]


class DocsHistoryEntry(Base):
    """One page in the back or forward stack; position 0 is the newest."""

    __tablename__ = "docs_history"
    __table_args__ = (
        CheckConstraint("stack IN ('back', 'forward')", name="stack"),
        CheckConstraint("position BETWEEN 0 AND 49", name="position"),
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("project_ui.project_id", ondelete="CASCADE"), primary_key=True
    )
    stack: Mapped[str] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    page: Mapped[str]
