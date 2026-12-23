"""Notes about the database itself, such as which old files were imported."""

from __future__ import annotations

from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base


class Meta(Base):
    __tablename__ = "meta"

    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]
