"""An agent or shell session: a tab in the agent panel, or a run of a background agent."""

from __future__ import annotations

from sqlalchemy import ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base


class AgentSession(Base):
    __tablename__ = "agent_sessions"

    id: Mapped[str] = mapped_column(primary_key=True)  # record id, stable across restarts
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    # The source the session runs in (its main repository or one of its worktrees); empty for
    # the vault, or once the source is removed.
    source_id: Mapped[int | None] = mapped_column(ForeignKey("project_sources.id", ondelete="SET NULL"))
    preset: Mapped[str]
    preset_label: Mapped[str]
    name: Mapped[str] = mapped_column(default="", server_default="")
    # The folder it runs in. Its label (source, source:branch, vault) is worked out when read.
    cwd: Mapped[str]
    # The agent CLI's own conversation id, if known.
    cli_session_id: Mapped[str | None]
    resumable: Mapped[bool] = mapped_column(default=False, server_default=text("0"))
    created_at: Mapped[str]
    last_used_at: Mapped[str]
    # Has a tab in the agent panel; survives Dusk stopping, so the tab comes back.
    is_open: Mapped[bool] = mapped_column(default=False, server_default=text("0"))
    tab_order: Mapped[int | None]
    # A run of a background agent. The panel never shows it.
    is_run: Mapped[bool] = mapped_column(default=False, server_default=text("0"))


Index("agent_sessions_by_project", AgentSession.project_id, AgentSession.last_used_at.desc())
