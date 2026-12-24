"""The state database: migrations, adopting phase 1 databases, backups and version checks."""

from __future__ import annotations

import json
import multiprocessing
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import text

from dusk.common.errors import DuskError
from dusk.db import db_path, session, transaction, upgrade
from dusk.db.models import AgentSession, AppUi

# The schema phase 1 created with plain SQL, before Alembic (PRAGMA user_version = 1).
PHASE_1_SQL = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE ui_state (scope TEXT NOT NULL, section TEXT NOT NULL, value TEXT NOT NULL,
    updated_at TEXT NOT NULL, PRIMARY KEY (scope, section));
CREATE TABLE agent_sessions (id TEXT PRIMARY KEY, project TEXT NOT NULL, preset TEXT NOT NULL,
    preset_label TEXT NOT NULL, name TEXT NOT NULL DEFAULT '', cwd TEXT NOT NULL,
    cwd_label TEXT NOT NULL DEFAULT '', cli_session_id TEXT, resumable INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL, last_used_at TEXT NOT NULL, is_open INTEGER NOT NULL DEFAULT 0,
    tab_order INTEGER);
CREATE INDEX agent_sessions_by_project ON agent_sessions (project, last_used_at DESC);
PRAGMA user_version = 1;
"""


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "dusk-home"
    monkeypatch.setenv("DUSK_HOME", str(home))
    return home


def _tables(path: Path) -> set[str]:
    with sqlite3.connect(path) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_new_database_is_created_at_the_latest_migration(home: Path):
    with session() as s:
        assert s.scalars(text("SELECT 1")).one() == 1
    path = db_path()
    assert {"meta", "project_ui", "agent_sessions", "mcp_servers", "alembic_version"} <= _tables(path)
    assert upgrade.current_revision(path) == upgrade.head_revision()
    # A new database needs no backup.
    assert not (home / "backups").exists()


def test_phase_1_database_is_adopted_without_rebuilding(home: Path):
    home.mkdir(parents=True)
    path = home / "dusk.db"
    with sqlite3.connect(path) as conn:
        conn.executescript(PHASE_1_SQL)
        conn.execute(
            "INSERT INTO agent_sessions (id, project, preset, preset_label, cwd, created_at, "
            "last_used_at, is_open, tab_order) VALUES ('r1', 'demo', 'claude', 'Claude', '/x', "
            "'2026-12-22', '2026-12-22', 1, 1)"
        )
        conn.execute("INSERT INTO ui_state VALUES ('demo', 'code', '{\"repo\": \"app\"}', 'x')")
    # The project the session belongs to, imported by migration 0003.
    (home / "registry.json").write_text(json.dumps({"projects": {"demo": {"vault_path": str(home / "v")}}}))
    # Old JSON files must not be imported again: phase 1 already did.
    (home / "ui-state.json").write_text('{"agent_panel": {"open": true}}')

    with session() as s:
        row = s.get(AgentSession, "r1")
        assert row is not None and row.is_open and row.tab_order == 1
        # Its screen state went through the later migrations: the old file was not imported.
        assert s.get(AppUi, 1).agent_panel_open is None
    assert "ui_state" not in _tables(path)
    assert upgrade.current_revision(path) == upgrade.head_revision()


def test_older_database_is_backed_up_then_upgraded(home: Path):
    path = db_path()
    with upgrade.get_engine(path).connect() as conn:
        upgrade.command.upgrade(upgrade.alembic_config(conn), "0001")
        conn.commit()
    with transaction() as s:
        s.get(AppUi, 1).agent_panel_open = True
    assert upgrade.current_revision(path) == upgrade.head_revision()
    backups = list((home / "backups").glob("dusk-0001-*.db"))
    assert len(backups) == 1
    assert "ui_state" in _tables(backups[0])


def test_database_from_a_newer_dusk_is_refused(home: Path):
    path = db_path()
    with session():
        pass
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE alembic_version SET version_num = '9999'")
    upgrade._ready.clear()
    with pytest.raises(DuskError, match="newer version of Dusk"):
        with session():
            pass


def test_process_running_old_code_stops_after_an_upgrade(home: Path):
    with session():
        pass
    # Another, newer Dusk upgrades the database while this process keeps running.
    with sqlite3.connect(db_path()) as conn:
        conn.execute("UPDATE alembic_version SET version_num = '9999'")
    with pytest.raises(DuskError, match="restart it"):
        with transaction():
            pass


def test_unrecognised_database_is_left_alone(home: Path):
    home.mkdir(parents=True)
    with sqlite3.connect(home / "dusk.db") as conn:
        conn.execute("CREATE TABLE something_else (x)")
    with pytest.raises(DuskError, match="does not recognise"):
        with session():
            pass


def _open_db(home: str) -> str:
    import os

    os.environ["DUSK_HOME"] = home
    from dusk.db import db_path as path_of
    from dusk.db import upgrade as up

    return up.ensure_ready(path_of())


def test_processes_starting_together_upgrade_once(home: Path):
    context = multiprocessing.get_context("spawn")
    with context.Pool(4) as pool:
        heads = pool.map(_open_db, [str(home)] * 4)
    assert set(heads) == {upgrade.head_revision()}
    with sqlite3.connect(home / "dusk.db") as conn:
        assert conn.execute("SELECT count(*) FROM alembic_version").fetchone()[0] == 1
    assert not (home / "backups").exists()


def test_status_reports_pending_migrations(home: Path):
    path = db_path()
    assert upgrade.status(path)["exists"] is False
    assert not path.exists()  # status does not create the database
    with upgrade.get_engine(path).connect() as conn:
        upgrade.command.upgrade(upgrade.alembic_config(conn), "0001")
        conn.commit()
    st = upgrade.status(path)
    assert st["current"] == "0001"
    assert [p.split(":")[0] for p in st["pending"]] == ["0002", "0003", "0004", "0005", "0006", "0007", "0008", "0009", "0010", "0011", "0012"]


def test_status_reports_a_phase_1_database_as_adopted_not_pending(home: Path):
    home.mkdir(parents=True)
    path = home / "dusk.db"
    with sqlite3.connect(path) as conn:
        conn.executescript(PHASE_1_SQL)
    st = upgrade.status(path)
    assert st["current"] is None
    assert st["adopt_at"] == upgrade.PHASE_1_REVISION
    # Adopting it at 0002 leaves only the later migrations to run.
    assert [p.split(":")[0] for p in st["pending"]] == ["0003", "0004", "0005", "0006", "0007", "0008", "0009", "0010", "0011", "0012"]
    assert upgrade.current_revision(path) is None  # status changed nothing


def test_status_flags_an_unrecognised_database(home: Path):
    home.mkdir(parents=True)
    with sqlite3.connect(home / "dusk.db") as conn:
        conn.execute("CREATE TABLE something_else (x)")
    st = upgrade.status(home / "dusk.db")
    assert st["unrecognised"] is True and st["pending"] == []


def test_models_match_the_migrations(home: Path):
    """A new database built by the migrations has exactly the tables the models describe."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from dusk.db.engine import get_engine
    from dusk.db.models import Base

    with session():
        pass
    with get_engine(db_path()).connect() as conn:
        diffs = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diffs == []


def test_upgrades_are_quiet_when_logging_is_on(home: Path, caplog: pytest.LogCaptureFixture):
    """MCP servers turn logging on; Alembic's step-by-step messages must not appear there."""
    import logging

    caplog.set_level(logging.INFO)
    with session():
        pass
    assert upgrade.current_revision(db_path()) == upgrade.head_revision()
    assert [r.getMessage() for r in caplog.records if r.name.startswith("alembic")] == []
