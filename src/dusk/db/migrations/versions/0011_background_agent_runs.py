"""Add background_agent_runs, and mark the agent sessions that are runs.

Revision ID: 0011
Revises: 0010
Created: 2026-12-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "background_agent_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("agent_id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.Text(), nullable=True),
        sa.Column("started_at", sa.Text(), nullable=False),
        sa.Column("ended_at", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["background_agents.id"],
            ondelete="CASCADE",
            name=op.f("fk_background_agent_runs_agent_id_background_agents"),
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["agent_sessions.id"],
            ondelete="SET NULL",
            name=op.f("fk_background_agent_runs_session_id_agent_sessions"),
        ),
    )
    op.create_index("background_agent_runs_by_agent", "background_agent_runs", ["agent_id"])
    op.add_column("agent_sessions", sa.Column("is_run", sa.Integer(), nullable=False, server_default=sa.text("0")))


def downgrade() -> None:
    op.drop_column("agent_sessions", "is_run")
    op.drop_table("background_agent_runs")
