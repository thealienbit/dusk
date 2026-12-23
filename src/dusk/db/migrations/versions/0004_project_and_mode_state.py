"""Project and mode state: project_ui and the Docs, Code and Runtime state tables.

Revision ID: 0004
Revises: 0003
Created: 2026-12-23

Converts phase 1's `ui_state` rows, then drops `ui_state`:
- (<slug>, 'code') JSON becomes `code_state`, `code_source_state`, `code_worktree_state` and
  `code_expanded_dirs`. Repository names are matched to the project's sources; keys of the
  form `<repo>::<worktree>` are split into source and worktree.
- (<slug>, 'agent') becomes `project_ui.active_agent_session_id`, if that session exists.
Rows for projects or sources that no longer exist are dropped.

Self-contained on purpose: it must not import Dusk's models, which will change later.
"""

from __future__ import annotations

import json
from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

REMEMBERED_WORKTREES = 50


def upgrade() -> None:
    op.create_table(
        "project_ui",
        sa.Column("project_id", sa.Integer(), primary_key=True),
        sa.Column("active_mode", sa.Text(), nullable=True),
        sa.Column("active_agent_session_id", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], ondelete="CASCADE",
            name=op.f("fk_project_ui_project_id_projects"),
        ),
        sa.ForeignKeyConstraint(
            ["active_agent_session_id"], ["agent_sessions.id"], ondelete="SET NULL",
            name=op.f("fk_project_ui_active_agent_session_id_agent_sessions"),
        ),
        sa.CheckConstraint(
            "active_mode IS NULL OR active_mode IN ('docs', 'code', 'runtime', 'diagrams')",
            name=op.f("ck_project_ui_active_mode"),
        ),
    )
    op.create_table(
        "docs_state",
        sa.Column("project_id", sa.Integer(), primary_key=True),
        sa.Column("current_page", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project_ui.project_id"], ondelete="CASCADE",
            name=op.f("fk_docs_state_project_id_project_ui"),
        ),
    )
    op.create_table(
        "docs_history",
        sa.Column("project_id", sa.Integer(), primary_key=True),
        sa.Column("stack", sa.Text(), primary_key=True),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("page", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project_ui.project_id"], ondelete="CASCADE",
            name=op.f("fk_docs_history_project_id_project_ui"),
        ),
        sa.CheckConstraint("stack IN ('back', 'forward')", name=op.f("ck_docs_history_stack")),
        sa.CheckConstraint("position BETWEEN 0 AND 49", name=op.f("ck_docs_history_position")),
    )
    op.create_table(
        "code_state",
        sa.Column("project_id", sa.Integer(), primary_key=True),
        sa.Column("active_source_id", sa.Integer(), nullable=True),
        sa.Column("side_panel_tab", sa.Text(), nullable=True),
        sa.Column("diff_base", sa.Text(), nullable=True),
        sa.Column("view", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project_ui.project_id"], ondelete="CASCADE",
            name=op.f("fk_code_state_project_id_project_ui"),
        ),
        sa.ForeignKeyConstraint(
            ["active_source_id"], ["project_sources.id"], ondelete="SET NULL",
            name=op.f("fk_code_state_active_source_id_project_sources"),
        ),
        sa.CheckConstraint(
            "side_panel_tab IS NULL OR side_panel_tab IN ('files', 'changes')",
            name=op.f("ck_code_state_side_panel_tab"),
        ),
        sa.CheckConstraint(
            "diff_base IS NULL OR diff_base IN ('HEAD', 'tracked')", name=op.f("ck_code_state_diff_base")
        ),
        sa.CheckConstraint("view IS NULL OR view IN ('code', 'diff')", name=op.f("ck_code_state_view")),
    )
    op.create_table(
        "code_source_state",
        sa.Column("source_id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("active_worktree", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"], ["project_sources.id"], ondelete="CASCADE",
            name=op.f("fk_code_source_state_source_id_project_sources"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project_ui.project_id"], ondelete="CASCADE",
            name=op.f("fk_code_source_state_project_id_project_ui"),
        ),
    )
    op.create_table(
        "code_worktree_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("worktree_path", sa.Text(), nullable=False),
        sa.Column("open_file", sa.Text(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project_ui.project_id"], ondelete="CASCADE",
            name=op.f("fk_code_worktree_state_project_id_project_ui"),
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["project_sources.id"], ondelete="CASCADE",
            name=op.f("fk_code_worktree_state_source_id_project_sources"),
        ),
        sa.UniqueConstraint(
            "source_id", "worktree_path", name=op.f("uq_code_worktree_state_source_id_worktree_path")
        ),
    )
    op.create_table(
        "code_expanded_dirs",
        sa.Column("worktree_id", sa.Integer(), primary_key=True),
        sa.Column("dir_path", sa.Text(), primary_key=True),
        sa.ForeignKeyConstraint(
            ["worktree_id"], ["code_worktree_state.id"], ondelete="CASCADE",
            name=op.f("fk_code_expanded_dirs_worktree_id_code_worktree_state"),
        ),
    )
    op.create_table(
        "runtime_view_state",
        sa.Column("project_id", sa.Integer(), primary_key=True),
        sa.Column("selected_log", sa.Text(), nullable=True),
        sa.Column("log_filter", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project_ui.project_id"], ondelete="CASCADE",
            name=op.f("fk_runtime_view_state_project_id_project_ui"),
        ),
    )

    conn = op.get_bind()
    projects = dict(conn.execute(sa.text("SELECT slug, id FROM projects")).all())
    rows = conn.execute(sa.text("SELECT scope, section, value FROM ui_state WHERE scope != ''")).all()
    for slug, section, value in rows:
        project_id = projects.get(slug)
        if project_id is None:
            continue
        try:
            data = json.loads(value)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        _ensure_project_ui(conn, project_id)
        if section == "agent":
            _convert_agent(conn, project_id, data)
        elif section == "code":
            _convert_code(conn, project_id, data)
    op.drop_table("ui_state")


def downgrade() -> None:
    op.create_table(
        "ui_state",
        sa.Column("scope", sa.Text(), primary_key=True),
        sa.Column("section", sa.Text(), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
    )
    for table in (
        "runtime_view_state",
        "code_expanded_dirs",
        "code_worktree_state",
        "code_source_state",
        "code_state",
        "docs_history",
        "docs_state",
        "project_ui",
    ):
        op.drop_table(table)


# --- data ---------------------------------------------------------------------------


def _ensure_project_ui(conn: sa.Connection, project_id: int) -> None:
    conn.execute(
        sa.text("INSERT OR IGNORE INTO project_ui (project_id) VALUES (:id)"), {"id": project_id}
    )


def _convert_agent(conn: sa.Connection, project_id: int, data: dict[str, Any]) -> None:
    record = data.get("active_record")
    if not isinstance(record, str):
        return
    exists = conn.execute(
        sa.text("SELECT 1 FROM agent_sessions WHERE id = :id"), {"id": record}
    ).scalar()
    if exists:
        conn.execute(
            sa.text("UPDATE project_ui SET active_agent_session_id = :r WHERE project_id = :p"),
            {"r": record, "p": project_id},
        )


def _choice(value: Any, allowed: tuple[str, ...]) -> str | None:
    return value if value in allowed else None


def _split_key(key: Any) -> tuple[str, str] | None:
    if not isinstance(key, str) or "::" not in key:
        return None
    repo, worktree = key.split("::", 1)
    return (repo, worktree) if repo and worktree else None


def _convert_code(conn: sa.Connection, project_id: int, data: dict[str, Any]) -> None:
    sources = dict(
        conn.execute(
            sa.text("SELECT name, id FROM project_sources WHERE project_id = :p"), {"p": project_id}
        ).all()
    )
    conn.execute(
        sa.text(
            "INSERT INTO code_state (project_id, active_source_id, side_panel_tab, diff_base, view) "
            "VALUES (:p, :source, :tab, :base, :view)"
        ),
        {
            "p": project_id,
            "source": sources.get(data.get("repo")) if isinstance(data.get("repo"), str) else None,
            "tab": _choice(data.get("sidebarTab"), ("files", "changes")),
            "base": _choice(data.get("diffBase"), ("HEAD", "tracked")),
            "view": _choice(data.get("viewMode"), ("code", "diff")),
        },
    )
    worktree_by_repo = data.get("worktreeByRepo")
    if isinstance(worktree_by_repo, dict):
        for repo, worktree in worktree_by_repo.items():
            if repo in sources and isinstance(worktree, str) and worktree:
                conn.execute(
                    sa.text(
                        "INSERT INTO code_source_state (source_id, project_id, active_worktree) "
                        "VALUES (:s, :p, :w)"
                    ),
                    {"s": sources[repo], "p": project_id, "w": worktree},
                )

    files = data.get("fileByWorktree") if isinstance(data.get("fileByWorktree"), dict) else {}
    expanded = (
        data.get("expandedByWorktree") if isinstance(data.get("expandedByWorktree"), dict) else {}
    )
    # Keys are oldest first, as the browser kept them; keep the newest 50 per source.
    order: list[str] = list(dict.fromkeys([*files, *expanded]))
    by_source: dict[int, list[tuple[str, str]]] = {}
    for key in order:
        split = _split_key(key)
        if split is None or split[0] not in sources:
            continue
        by_source.setdefault(sources[split[0]], []).append((key, split[1]))
    for source_id, entries in by_source.items():
        for position, (key, worktree) in enumerate(entries[-REMEMBERED_WORKTREES:]):
            file = files.get(key)
            worktree_id = conn.execute(
                sa.text(
                    "INSERT INTO code_worktree_state "
                    "(project_id, source_id, worktree_path, open_file, position) "
                    "VALUES (:p, :s, :w, :f, :pos) RETURNING id"
                ),
                {
                    "p": project_id,
                    "s": source_id,
                    "w": worktree,
                    "f": file if isinstance(file, str) and file else None,
                    "pos": position,
                },
            ).scalar_one()
            dirs = expanded.get(key)
            if isinstance(dirs, list):
                for dir_path in dict.fromkeys(d for d in dirs if isinstance(d, str) and d):
                    conn.execute(
                        sa.text(
                            "INSERT INTO code_expanded_dirs (worktree_id, dir_path) VALUES (:w, :d)"
                        ),
                        {"w": worktree_id, "d": dir_path},
                    )
