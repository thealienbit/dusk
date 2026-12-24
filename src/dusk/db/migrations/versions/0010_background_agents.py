"""Add background_agents: the agents a user designed for a project.

Revision ID: 0010
Revises: 0009
Created: 2026-12-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "background_agents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("preset", sa.Text(), nullable=False),
        sa.Column("cwd", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            ondelete="CASCADE",
            name=op.f("fk_background_agents_project_id_projects"),
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["project_sources.id"],
            ondelete="SET NULL",
            name=op.f("fk_background_agents_source_id_project_sources"),
        ),
        sa.UniqueConstraint("project_id", "name", name=op.f("uq_background_agents_project_id_name")),
    )


def downgrade() -> None:
    op.drop_table("background_agents")
