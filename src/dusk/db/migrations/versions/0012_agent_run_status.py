"""Add what a background agent reports about its run, and which agents come with Dusk.

Revision ID: 0012
Revises: 0011
Created: 2026-12-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("background_agent_runs", sa.Column("status", sa.Text(), nullable=True))
    op.add_column("background_agent_runs", sa.Column("summary", sa.Text(), nullable=False, server_default=""))
    op.add_column("background_agents", sa.Column("predefined", sa.Text(), nullable=True))
    op.create_index("background_agents_predefined", "background_agents", ["project_id", "predefined"], unique=True)


def downgrade() -> None:
    op.drop_index("background_agents_predefined", "background_agents")
    op.drop_column("background_agents", "predefined")
    op.drop_column("background_agent_runs", "summary")
    op.drop_column("background_agent_runs", "status")
