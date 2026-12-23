"""Runtime mode: the selected log and the log filter."""

from __future__ import annotations

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base


class RuntimeViewState(Base):
    __tablename__ = "runtime_view_state"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("project_ui.project_id", ondelete="CASCADE"), primary_key=True
    )
    # A service name, or "infra".
    selected_log: Mapped[str | None]
    log_filter: Mapped[str | None]
