"""Agent sessions point at their project and source with foreign keys.

Revision ID: 0005
Revises: 0004
Created: 2026-12-23

Rebuilds `agent_sessions`:
- `project` (a slug) becomes `project_id`, deleted with its project. Rows of projects that no
  longer exist are dropped.
- `source_id` is new: the source whose main repository or worktree the session's folder is,
  found by asking git. It stays empty for the vault and for folders that no longer exist.
- `cwd_label` is dropped; the label is worked out when read, so it follows branch changes.

Dropping the old table clears `project_ui.active_agent_session_id` (ON DELETE SET NULL), so
those values are kept aside and put back.

Self-contained on purpose: it must not import Dusk's models, which will change later.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

COLUMNS = (
    "id, project_id, source_id, preset, preset_label, name, cwd, cli_session_id, resumable, "
    "created_at, last_used_at, is_open, tab_order"
)


def _create(name: str) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("preset", sa.Text(), nullable=False),
        sa.Column("preset_label", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False, server_default=""),
        sa.Column("cwd", sa.Text(), nullable=False),
        sa.Column("cli_session_id", sa.Text(), nullable=True),
        sa.Column("resumable", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("last_used_at", sa.Text(), nullable=False),
        sa.Column("is_open", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("tab_order", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], ondelete="CASCADE",
            name=op.f("fk_agent_sessions_project_id_projects"),
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["project_sources.id"], ondelete="SET NULL",
            name=op.f("fk_agent_sessions_source_id_project_sources"),
        ),
    )


def _main_repository(folder: Path) -> Path | None:
    """The main repository a git checkout or linked worktree belongs to."""
    if not folder.is_dir():
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(folder), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    return Path(proc.stdout.strip()).resolve().parent


def _source_for(cwd: str, sources: list[tuple[int, Path]]) -> int | None:
    folder = Path(cwd).expanduser().resolve()
    for source_id, path in sources:
        if folder == path or folder.is_relative_to(path):
            return source_id
    main = _main_repository(folder)
    if main is not None:
        for source_id, path in sources:
            if main == path:
                return source_id
    return None


def upgrade() -> None:
    conn = op.get_bind()
    active = conn.execute(
        sa.text(
            "SELECT project_id, active_agent_session_id FROM project_ui "
            "WHERE active_agent_session_id IS NOT NULL"
        )
    ).all()
    projects = dict(conn.execute(sa.text("SELECT slug, id FROM projects")).all())
    sources: dict[int, list[tuple[int, Path]]] = {}
    for source_id, project_id, path in conn.execute(
        sa.text("SELECT id, project_id, path FROM project_sources")
    ):
        sources.setdefault(project_id, []).append((source_id, Path(path).resolve()))

    _create("agent_sessions_new")
    rows = conn.execute(
        sa.text(
            "SELECT id, project, preset, preset_label, name, cwd, cli_session_id, resumable, "
            "created_at, last_used_at, is_open, tab_order FROM agent_sessions"
        )
    ).mappings().all()
    found: dict[tuple[int, str], int | None] = {}
    for row in rows:
        project_id = projects.get(row["project"])
        if project_id is None:
            continue
        key = (project_id, row["cwd"])
        if key not in found:
            found[key] = _source_for(row["cwd"], sources.get(project_id, []))
        conn.execute(
            sa.text(
                f"INSERT INTO agent_sessions_new ({COLUMNS}) VALUES (:id, :project_id, :source_id, "
                ":preset, :preset_label, :name, :cwd, :cli_session_id, :resumable, :created_at, "
                ":last_used_at, :is_open, :tab_order)"
            ),
            {**row, "project_id": project_id, "source_id": found[key]},
        )

    op.drop_index("agent_sessions_by_project", table_name="agent_sessions")
    op.drop_table("agent_sessions")
    op.rename_table("agent_sessions_new", "agent_sessions")
    op.create_index(
        "agent_sessions_by_project", "agent_sessions", ["project_id", sa.text("last_used_at DESC")]
    )
    for project_id, record in active:
        conn.execute(
            sa.text(
                "UPDATE project_ui SET active_agent_session_id = :r WHERE project_id = :p "
                "AND EXISTS (SELECT 1 FROM agent_sessions WHERE id = :r)"
            ),
            {"r": record, "p": project_id},
        )


def downgrade() -> None:
    conn = op.get_bind()
    active = conn.execute(
        sa.text(
            "SELECT project_id, active_agent_session_id FROM project_ui "
            "WHERE active_agent_session_id IS NOT NULL"
        )
    ).all()
    op.create_table(
        "agent_sessions_old",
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
    conn.execute(
        sa.text(
            "INSERT INTO agent_sessions_old (id, project, preset, preset_label, name, cwd, "
            "cli_session_id, resumable, created_at, last_used_at, is_open, tab_order) "
            "SELECT a.id, p.slug, a.preset, a.preset_label, a.name, a.cwd, a.cli_session_id, "
            "a.resumable, a.created_at, a.last_used_at, a.is_open, a.tab_order "
            "FROM agent_sessions a JOIN projects p ON p.id = a.project_id"
        )
    )
    op.drop_index("agent_sessions_by_project", table_name="agent_sessions")
    op.drop_table("agent_sessions")
    op.rename_table("agent_sessions_old", "agent_sessions")
    op.create_index("agent_sessions_by_project", "agent_sessions", ["project", sa.text("last_used_at DESC")])
    for project_id, record in active:
        conn.execute(
            sa.text("UPDATE project_ui SET active_agent_session_id = :r WHERE project_id = :p"),
            {"r": record, "p": project_id},
        )
