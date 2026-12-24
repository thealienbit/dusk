"""An agent the user designed for a project: what it does, and how to start it."""

from __future__ import annotations

from sqlalchemy import ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base


class BackgroundAgent(Base):
    __tablename__ = "background_agents"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    # The source its folder belongs to; empty for the vault, or once the source is removed.
    source_id: Mapped[int | None] = mapped_column(ForeignKey("project_sources.id", ondelete="SET NULL"))
    name: Mapped[str]
    description: Mapped[str]
    instructions: Mapped[str]  # empty for a predefined agent the user did not edit: Dusk has them
    preset: Mapped[str]  # which agent CLI, an id from `dusk.agent_clis`
    cwd: Mapped[str]  # the folder it works in
    # Goes up with each edit, so that an edit of an older version is refused.
    version: Mapped[int]
    created_at: Mapped[str]
    updated_at: Mapped[str]
    # Which agent that comes with Dusk it is (see `background_agents/predefined.py`), if any.
    predefined: Mapped[str | None]


Index("background_agents_predefined", BackgroundAgent.project_id, BackgroundAgent.predefined, unique=True)
