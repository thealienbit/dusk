"""Dusk-wide layout: the agent panel and the side panel. One row, id 1."""

from __future__ import annotations

from sqlalchemy import CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base


class AppUi(Base):
    __tablename__ = "app_ui"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint("agent_panel_open IN (0, 1)", name="agent_panel_open"),
        CheckConstraint("agent_panel_width BETWEEN 1 AND 10000", name="agent_panel_width"),
        CheckConstraint("side_panel_width BETWEEN 1 AND 10000", name="side_panel_width"),
        CheckConstraint("side_panel_collapsed IN (0, 1)", name="side_panel_collapsed"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Each is None until first saved, so the browser knows to send what it has.
    agent_panel_open: Mapped[bool | None]
    agent_panel_width: Mapped[int | None]
    side_panel_width: Mapped[int | None]
    side_panel_collapsed: Mapped[bool | None]
