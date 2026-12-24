"""VS Code as a third code editor, and where its code-server program is.

Revision ID: 0009
Revises: 0008
Created: 2026-12-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

KEPT = (
    "id, neovim_binary, neovim_config_mode, neovim_appname, neovim_config_path, "
    "neovim_restore_session, terminal_font_family, terminal_font_size, default_agent_preset, "
    "theme, dark_theme"
)


def _rebuild(editors: str, extra: list[sa.Column], columns: str, values: str) -> None:
    """SQLite cannot change a CHECK in place, and Alembic's batch mode would drop the others."""
    op.rename_table("app_settings", "app_settings_old")
    op.create_table(
        "app_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code_editor", sa.Text(), nullable=False),
        sa.Column("neovim_binary", sa.Text(), nullable=False),
        sa.Column("neovim_config_mode", sa.Text(), nullable=False),
        sa.Column("neovim_appname", sa.Text(), nullable=False),
        sa.Column("neovim_config_path", sa.Text(), nullable=False),
        sa.Column("neovim_restore_session", sa.Integer(), nullable=False),
        *extra,
        sa.Column("terminal_font_family", sa.Text(), nullable=False),
        sa.Column("terminal_font_size", sa.Integer(), nullable=False),
        sa.Column("default_agent_preset", sa.Text(), nullable=False),
        sa.Column("theme", sa.Text(), nullable=True),
        sa.Column("dark_theme", sa.Text(), nullable=True),
        sa.CheckConstraint("id = 1", name=op.f("ck_app_settings_single_row")),
        sa.CheckConstraint(f"code_editor IN ({editors})", name=op.f("ck_app_settings_code_editor")),
        sa.CheckConstraint(
            "neovim_config_mode IN ('default', 'appname', 'custom_init', 'clean')",
            name=op.f("ck_app_settings_neovim_config_mode"),
        ),
        sa.CheckConstraint(
            "neovim_restore_session IN (0, 1)", name=op.f("ck_app_settings_neovim_restore_session")
        ),
        sa.CheckConstraint(
            "terminal_font_size BETWEEN 10 AND 22", name=op.f("ck_app_settings_terminal_font_size")
        ),
        sa.CheckConstraint("theme IS NULL OR theme IN ('light', 'dark')", name=op.f("ck_app_settings_theme")),
        sa.CheckConstraint(
            "dark_theme IS NULL OR dark_theme IN ('dark', 'dim')", name=op.f("ck_app_settings_dark_theme")
        ),
    )
    op.execute(
        f"INSERT INTO app_settings ({KEPT}, {columns}) SELECT {KEPT}, {values} FROM app_settings_old"
    )
    op.drop_table("app_settings_old")


def upgrade() -> None:
    _rebuild(
        "'codemirror', 'neovim', 'vscode'",
        [sa.Column("vscode_binary", sa.Text(), nullable=False)],
        "code_editor, vscode_binary",
        "code_editor, ''",
    )


def downgrade() -> None:
    _rebuild(
        "'codemirror', 'neovim'",
        [],
        "code_editor",
        "CASE code_editor WHEN 'vscode' THEN 'codemirror' ELSE code_editor END",
    )
