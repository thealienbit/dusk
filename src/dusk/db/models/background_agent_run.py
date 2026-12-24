"""One run of a background agent: which session it was, and when."""

from __future__ import annotations

from sqlalchemy import ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base


class BackgroundAgentRun(Base):
    __tablename__ = "background_agent_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("background_agents.id", ondelete="CASCADE"))
    # Empty once Dusk has removed the old session. The run can't be resumed then.
    session_id: Mapped[str | None] = mapped_column(ForeignKey("agent_sessions.id", ondelete="SET NULL"))
    started_at: Mapped[str]
    # Empty while it runs, and if Dusk was killed. Whether it runs is known by its terminal.
    ended_at: Mapped[str | None]
    # What the agent reported last: working, needs_you or done. Empty if it reported nothing.
    status: Mapped[str | None]
    summary: Mapped[str] = mapped_column(default="", server_default="")


Index("background_agent_runs_by_agent", BackgroundAgentRun.agent_id)
