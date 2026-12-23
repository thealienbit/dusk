"""Diagrams mode: the drawing open in each project.

Revision ID: 0007
Revises: 0006
Created: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "diagrams_state",
        sa.Column("project_id", sa.Integer(), primary_key=True),
        sa.Column("open_drawing", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project_ui.project_id"], ondelete="CASCADE",
            name=op.f("fk_diagrams_state_project_id_project_ui"),
        ),
    )


def downgrade() -> None:
    op.drop_table("diagrams_state")
