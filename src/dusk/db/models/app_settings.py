"""Dusk's settings: one row, id 1."""

from __future__ import annotations

from sqlalchemy import CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base


class AppSettings(Base):
    __tablename__ = "app_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint("code_editor IN ('codemirror', 'neovim', 'vscode')", name="code_editor"),
        CheckConstraint(
            "neovim_config_mode IN ('default', 'appname', 'custom_init', 'clean')",
            name="neovim_config_mode",
        ),
        CheckConstraint("neovim_restore_session IN (0, 1)", name="neovim_restore_session"),
        CheckConstraint("terminal_font_size BETWEEN 10 AND 22", name="terminal_font_size"),
        CheckConstraint("theme IS NULL OR theme IN ('light', 'dark')", name="theme"),
        CheckConstraint("dark_theme IS NULL OR dark_theme IN ('dark', 'dim')", name="dark_theme"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code_editor: Mapped[str]
    neovim_binary: Mapped[str]
    neovim_config_mode: Mapped[str]
    neovim_appname: Mapped[str]
    neovim_config_path: Mapped[str]
    neovim_restore_session: Mapped[bool]
    vscode_binary: Mapped[str]
    terminal_font_family: Mapped[str]
    terminal_font_size: Mapped[int]
    default_agent_preset: Mapped[str]
    # None until the browser first sends it.
    theme: Mapped[str | None]
    dark_theme: Mapped[str | None]
