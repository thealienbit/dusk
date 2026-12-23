"""A tab in the agent panel: an agent or shell session, and whether its tab is open."""

from __future__ import annotations

from sqlalchemy import Index, text
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base


class AgentSession(Base):
    __tablename__ = "agent_sessions"

    id: Mapped[str] = mapped_column(primary_key=True)  # record id, stable across restarts
    project: Mapped[str]
    preset: Mapped[str]
    preset_label: Mapped[str]
    name: Mapped[str] = mapped_column(default="", server_default="")
    cwd: Mapped[str]
    cwd_label: Mapped[str] = mapped_column(default="", server_default="")
    # The agent CLI's own conversation id, if known.
    cli_session_id: Mapped[str | None]
    resumable: Mapped[bool] = mapped_column(default=False, server_default=text("0"))
    created_at: Mapped[str]
    last_used_at: Mapped[str]
    # Has a tab in the agent panel; survives Dusk stopping, so the tab comes back.
    is_open: Mapped[bool] = mapped_column(default=False, server_default=text("0"))
    tab_order: Mapped[int | None]


Index("agent_sessions_by_project", AgentSession.project, AgentSession.last_used_at.desc())
