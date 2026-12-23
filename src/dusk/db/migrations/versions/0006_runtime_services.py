"""Runtime services: each service's worktree and the process Dusk started, in runtime_services.

Revision ID: 0006
Revises: 0005
Created: 2026-12-23

Imports, for each registered project, `<DUSK_HOME>/runtime/<project>/state.json` (the worktree
each service last ran from) and `pids/<service>.pid` (the process Dusk started). A PID file's
modification time is when the PID was recorded: Dusk uses it to tell a reused PID from its own
process, so it becomes `pid_recorded_at`. The files are left in place, and listed in
`meta.imported_files`.

Self-contained on purpose: it must not import Dusk's models, which will change later.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import sqlalchemy as sa
from alembic import op

from dusk.constants import get_home

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "runtime_services",
        sa.Column("project_id", sa.Integer(), primary_key=True),
        sa.Column("service", sa.Text(), primary_key=True),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("worktree_path", sa.Text(), nullable=True),
        sa.Column("pid", sa.Integer(), nullable=True),
        sa.Column("pid_recorded_at", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], ondelete="CASCADE",
            name=op.f("fk_runtime_services_project_id_projects"),
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["project_sources.id"], ondelete="SET NULL",
            name=op.f("fk_runtime_services_source_id_project_sources"),
        ),
    )

    conn = op.get_bind()
    imported: list[str] = []
    for project_id, slug in conn.execute(sa.text("SELECT id, slug FROM projects")).all():
        root = get_home() / "runtime" / slug
        if not root.is_dir():
            continue
        sources = [
            (source_id, Path(path).resolve())
            for source_id, path in conn.execute(
                sa.text("SELECT id, path FROM project_sources WHERE project_id = :p"), {"p": project_id}
            )
        ]
        rows: dict[str, dict[str, object]] = {}

        worktrees = _read_worktrees(root / "state.json")
        if worktrees is not None:
            imported.append(str(root / "state.json"))
            for service, path in worktrees.items():
                rows.setdefault(service, {})["worktree_path"] = path
                rows[service]["source_id"] = _source_for(path, sources)

        for pid_file in sorted((root / "pids").glob("*.pid")):
            try:
                pid = int(pid_file.read_text(encoding="utf-8").strip())
                recorded_at = pid_file.stat().st_mtime
            except (OSError, ValueError):
                continue
            rows.setdefault(pid_file.stem, {}).update(pid=pid, pid_recorded_at=recorded_at)
            imported.append(str(pid_file))

        for service, values in rows.items():
            conn.execute(
                sa.text(
                    "INSERT INTO runtime_services "
                    "(project_id, service, source_id, worktree_path, pid, pid_recorded_at) "
                    "VALUES (:p, :service, :source_id, :worktree_path, :pid, :pid_recorded_at)"
                ),
                {
                    "p": project_id,
                    "service": service,
                    "source_id": values.get("source_id"),
                    "worktree_path": values.get("worktree_path"),
                    "pid": values.get("pid"),
                    "pid_recorded_at": values.get("pid_recorded_at"),
                },
            )
    if imported:
        _note_imported(conn, imported)


def downgrade() -> None:
    op.drop_table("runtime_services")


def _read_worktrees(path: Path) -> dict[str, str] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    worktrees = data.get("worktrees") if isinstance(data, dict) else None
    if not isinstance(worktrees, dict):
        return None
    return {str(k): str(v) for k, v in worktrees.items() if isinstance(v, str) and v}


def _main_repository(folder: Path) -> Path | None:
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


def _source_for(path: str, sources: list[tuple[int, Path]]) -> int | None:
    folder = Path(path).expanduser().resolve()
    for source_id, source_path in sources:
        if folder == source_path:
            return source_id
    main = _main_repository(folder)
    for source_id, source_path in sources:
        if main == source_path:
            return source_id
    return None


def _note_imported(conn: sa.Connection, files: list[str]) -> None:
    current = conn.execute(sa.text("SELECT value FROM meta WHERE key = 'imported_files'")).scalar()
    try:
        listed = json.loads(current) if current else []
    except ValueError:
        listed = []
    if not isinstance(listed, list):
        listed = []
    listed += [f for f in files if f not in listed]
    conn.execute(
        sa.text("INSERT OR REPLACE INTO meta (key, value) VALUES ('imported_files', :value)"),
        {"value": json.dumps(listed)},
    )
