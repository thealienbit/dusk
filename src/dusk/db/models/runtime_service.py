"""What Dusk knows about each runtime service of a project: its worktree and its process."""

from __future__ import annotations

from sqlalchemy import Float, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base


class RuntimeService(Base):
    __tablename__ = "runtime_services"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    # The name in _meta/runtime.yaml; a row outlives the service's removal from it.
    service: Mapped[str] = mapped_column(primary_key=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("project_sources.id", ondelete="SET NULL"))
    # The worktree the service last ran from.
    worktree_path: Mapped[str | None]
    # The process Dusk started (the leader of its process group), and when that was recorded,
    # in seconds since the epoch: a process that started later has reused the PID.
    pid: Mapped[int | None]
    pid_recorded_at: Mapped[float | None] = mapped_column(Float)
