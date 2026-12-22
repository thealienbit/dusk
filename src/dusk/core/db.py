"""Dusk's local state database: <DUSK_HOME>/dusk.db (SQLite).

It holds state that only Dusk writes and that several Dusk processes may touch at once:
agent sessions and their open tabs, and the web UI's screen state. Vault pages, runtime
manifests, shared env files, and settings stay as files; git worktrees and branches are
never stored, because git is their source of truth.

Every call opens a short-lived connection, so the database is safe to use from the web
server's worker threads, the MCP server, and the CLI at the same time.
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from dusk.constants import get_home

DB_FILENAME = "dusk.db"

# Each entry upgrades the schema by one version; never edit one that has shipped.
_MIGRATIONS: list[str] = [
    """
    CREATE TABLE meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    CREATE TABLE ui_state (
        scope TEXT NOT NULL,            -- '' for all projects, else a project slug
        section TEXT NOT NULL,
        value TEXT NOT NULL,            -- JSON
        updated_at TEXT NOT NULL,
        PRIMARY KEY (scope, section)
    );
    CREATE TABLE agent_sessions (
        id TEXT PRIMARY KEY,            -- record id, stable across restarts
        project TEXT NOT NULL,
        preset TEXT NOT NULL,
        preset_label TEXT NOT NULL,
        name TEXT NOT NULL DEFAULT '',
        cwd TEXT NOT NULL,
        cwd_label TEXT NOT NULL DEFAULT '',
        cli_session_id TEXT,            -- the agent CLI's own conversation id, if known
        resumable INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        last_used_at TEXT NOT NULL,
        is_open INTEGER NOT NULL DEFAULT 0,  -- has a tab in the agent panel
        tab_order INTEGER
    );
    CREATE INDEX agent_sessions_by_project ON agent_sessions (project, last_used_at DESC);
    """,
]

_migrated: set[Path] = set()


def db_path() -> Path:
    return get_home() / DB_FILENAME


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _open(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("BEGIN IMMEDIATE")
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        for index in range(version, len(_MIGRATIONS)):
            for statement in _MIGRATIONS[index].split(";"):
                if statement.strip():
                    conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {index + 1}")
        if version == 0:
            _import_legacy_files(conn)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """A connection to the current DUSK_HOME's database, created and upgraded on first use."""
    path = db_path()
    conn = _open(path)
    try:
        if path not in _migrated:
            _migrate(conn)
            _migrated.add(path)
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """A write transaction; other writers wait for it instead of interleaving."""
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


# --- one-time import of the JSON files earlier versions wrote -------------------------


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _import_legacy_files(conn: sqlite3.Connection) -> None:
    """Copy sessions/*.json and ui-state files into the new tables; the files are left as they are."""
    home = get_home()
    imported: list[str] = []
    stamp = now_iso()

    for path in sorted((home / "sessions").glob("*.json")):
        data = _read_json(path)
        records = data.get("sessions") if isinstance(data, dict) else data
        if not isinstance(records, list):
            continue
        for rec in records:
            if not isinstance(rec, dict) or not rec.get("id") or not rec.get("cwd"):
                continue
            conn.execute(
                """INSERT OR IGNORE INTO agent_sessions
                   (id, project, preset, preset_label, name, cwd, cwd_label, cli_session_id,
                    resumable, created_at, last_used_at, is_open)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                (
                    str(rec["id"]),
                    str(rec.get("project") or path.stem),
                    str(rec.get("preset") or ""),
                    str(rec.get("preset_label") or rec.get("preset") or ""),
                    str(rec.get("name") or ""),
                    str(rec["cwd"]),
                    str(rec.get("cwd_label") or ""),
                    rec.get("cli_session_id") or None,
                    1 if rec.get("resumable") else 0,
                    str(rec.get("created_at") or stamp),
                    str(rec.get("last_used_at") or rec.get("created_at") or stamp),
                ),
            )
        imported.append(str(path))

    ui_files = [("", home / "ui-state.json")]
    ui_files += [(p.stem, p) for p in sorted((home / "ui-state").glob("*.json"))]
    for scope, path in ui_files:
        data = _read_json(path)
        if not isinstance(data, dict):
            continue
        for section, value in data.items():
            conn.execute(
                "INSERT OR IGNORE INTO ui_state (scope, section, value, updated_at) VALUES (?, ?, ?, ?)",
                (scope, str(section), json.dumps(value), stamp),
            )
        imported.append(str(path))

    conn.execute(
        "INSERT OR REPLACE INTO meta (key, value) VALUES ('imported_files', ?)",
        (json.dumps(imported),),
    )
