"""Phase 1 tables: meta, ui_state and agent_sessions.

Revision ID: 0001
Revises:
Created: 2026-12-23

Databases created by phase 1 before Alembic (PRAGMA user_version = 1) already have these
tables and the import from 0002; dusk.db.upgrade marks them as being at 0002 without running
either migration. Their tables match these, except that the `id` and `key` primary keys
are not declared NOT NULL there; SQLite never stores NULL in them through Dusk.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "meta",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
    )
    op.create_table(
        "ui_state",
        sa.Column("scope", sa.Text(), primary_key=True),
        sa.Column("section", sa.Text(), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
    )
    op.create_table(
        "agent_sessions",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("project", sa.Text(), nullable=False),
        sa.Column("preset", sa.Text(), nullable=False),
        sa.Column("preset_label", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False, server_default=""),
        sa.Column("cwd", sa.Text(), nullable=False),
        sa.Column("cwd_label", sa.Text(), nullable=False, server_default=""),
        sa.Column("cli_session_id", sa.Text(), nullable=True),
        sa.Column("resumable", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("last_used_at", sa.Text(), nullable=False),
        sa.Column("is_open", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("tab_order", sa.Integer(), nullable=True),
    )
    op.create_index(
        "agent_sessions_by_project", "agent_sessions", ["project", sa.text("last_used_at DESC")]
    )


def downgrade() -> None:
    op.drop_index("agent_sessions_by_project", table_name="agent_sessions")
    op.drop_table("agent_sessions")
    op.drop_table("ui_state")
    op.drop_table("meta")
