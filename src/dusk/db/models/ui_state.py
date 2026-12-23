"""Web UI screen state, one JSON value per section (phase 1; replaced by typed tables later)."""

from __future__ import annotations

from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base


class UiState(Base):
    __tablename__ = "ui_state"

    # '' for state shared by all projects, else a project slug.
    scope: Mapped[str] = mapped_column(primary_key=True)
    section: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]  # JSON
    updated_at: Mapped[str]
