"""Projects and their source repositories."""

from __future__ import annotations

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dusk.db.models.base import Base


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    vault_path: Mapped[str]
    created_at: Mapped[str]  # a date, YYYY-MM-DD

    sources: Mapped[list[ProjectSource]] = relationship(
        back_populates="project",
        order_by="ProjectSource.name",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ProjectSource(Base):
    """A main repository checkout and the branch shared docs track."""

    __tablename__ = "project_sources"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str]
    path: Mapped[str]
    branch: Mapped[str]
    remote: Mapped[str]

    project: Mapped[Project] = relationship(back_populates="sources")
