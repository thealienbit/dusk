"""Code mode: the active source, and per source and worktree what was open."""

from __future__ import annotations

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base

REMEMBERED_WORKTREES = 50


class CodeState(Base):
    __tablename__ = "code_state"
    __table_args__ = (
        CheckConstraint(
            "side_panel_tab IS NULL OR side_panel_tab IN ('files', 'changes')", name="side_panel_tab"
        ),
        CheckConstraint("diff_base IS NULL OR diff_base IN ('HEAD', 'tracked')", name="diff_base"),
        CheckConstraint("view IS NULL OR view IN ('code', 'diff')", name="view"),
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("project_ui.project_id", ondelete="CASCADE"), primary_key=True
    )
    active_source_id: Mapped[int | None] = mapped_column(
        ForeignKey("project_sources.id", ondelete="SET NULL")
    )
    side_panel_tab: Mapped[str | None]
    diff_base: Mapped[str | None]
    view: Mapped[str | None]


class CodeSourceState(Base):
    """The worktree last selected for a source."""

    __tablename__ = "code_source_state"

    source_id: Mapped[int] = mapped_column(
        ForeignKey("project_sources.id", ondelete="CASCADE"), primary_key=True
    )
    project_id: Mapped[int] = mapped_column(ForeignKey("project_ui.project_id", ondelete="CASCADE"))
    active_worktree: Mapped[str]


class CodeWorktreeState(Base):
    """What was open in one worktree of a source. `position` orders them, highest most recent."""

    __tablename__ = "code_worktree_state"
    __table_args__ = (UniqueConstraint("source_id", "worktree_path"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project_ui.project_id", ondelete="CASCADE"))
    source_id: Mapped[int] = mapped_column(ForeignKey("project_sources.id", ondelete="CASCADE"))
    # A worktree's path, or "default" for the source's own checkout.
    worktree_path: Mapped[str]
    open_file: Mapped[str | None]
    position: Mapped[int]


class CodeExpandedDir(Base):
    __tablename__ = "code_expanded_dirs"

    worktree_id: Mapped[int] = mapped_column(
        ForeignKey("code_worktree_state.id", ondelete="CASCADE"), primary_key=True
    )
    dir_path: Mapped[str] = mapped_column(primary_key=True)
