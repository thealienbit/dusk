"""Diagrams mode: the drawing open in each project."""

from __future__ import annotations

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base


class DiagramsState(Base):
    __tablename__ = "diagrams_state"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("project_ui.project_id", ondelete="CASCADE"), primary_key=True
    )
    # A vault path such as Excalidraw/flow.excalidraw.md; checked when the drawing is opened.
    open_drawing: Mapped[str | None]
