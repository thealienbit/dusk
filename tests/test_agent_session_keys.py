"""Agent sessions point at their project and source (migration 0005)."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from pathlib import Path

import pytest

from dusk.constants import agent_log_path
from dusk.db import session
from dusk.registry import ProjectEntry, Registry
from dusk.ui import terminal
from dusk.ui.state.project import load_project_state
from dusk.ui.terminal import load_session_history, open_session_records, record_agent_session
from test_db import PHASE_1_SQL


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "dusk-home"
    monkeypatch.setenv("DUSK_HOME", str(home))
    terminal._labels_cache.clear()
    return home


def _git(*args: str) -> None:
    subprocess.run(["git", *args], check=True, capture_output=True)


def _repo(path: Path) -> Path:
    path.mkdir(parents=True)
    _git("init", "-q", "-b", "main", str(path))
    (path / "a.txt").write_text("a")
    _git("-C", str(path), "add", "-A")
    _git("-C", str(path), "-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "i")
    return path.resolve()


def _rows(home: Path, sql: str) -> list[tuple]:
    with sqlite3.connect(home / "dusk.db") as conn:
        return conn.execute(sql).fetchall()


def _session(project: str, record_id: str, cwd: Path, source: str | None = None, preset: str = "claude") -> None:
    record_agent_session(
        project,
        record_id=record_id,
        preset=preset,
        preset_label=preset,
        name="",
        cwd=str(cwd),
        source=source,
        cli_session_id=None,
        resumable=False,
    )


def test_phase_1_sessions_convert_to_project_and_source(home: Path, tmp_path: Path):
    app = _repo(tmp_path / "app")
    worktree = (tmp_path / "app-feature").resolve()
    _git("-C", str(app), "worktree", "add", "-q", "-b", "feature", str(worktree))
    vault = tmp_path / "vault"
    vault.mkdir()
    home.mkdir(parents=True)
    (home / "registry.json").write_text(
        json.dumps({"projects": {"demo": {"vault_path": str(vault), "sources": {"app": str(app)}}}})
    )
    rows = [
        ("main", "demo", app, "app"),
        ("worktree", "demo", worktree, "app:feature"),
        ("subfolder", "demo", app / "src", "app"),
        ("vault", "demo", vault.resolve(), "vault"),
        ("missing", "demo", tmp_path / "gone", "gone"),
        ("orphan", "removed-project", app, "app"),
    ]
    with sqlite3.connect(home / "dusk.db") as conn:
        conn.executescript(PHASE_1_SQL)
        for record, project, cwd, label in rows:
            conn.execute(
                "INSERT INTO agent_sessions (id, project, preset, preset_label, cwd, cwd_label, "
                "created_at, last_used_at, is_open, tab_order) VALUES (?, ?, 'claude', 'Claude', ?, ?, "
                "'x', ?, 1, ?)",
                (record, project, str(cwd), label, f"2026-12-0{len(record) % 9}", len(record)),
            )
        conn.execute(
            "INSERT INTO ui_state VALUES ('demo', 'agent', '{\"active_record\": \"worktree\"}', 'x')"
        )

    with session():  # runs the migrations
        pass
    sources = dict(
        _rows(
            home,
            "SELECT a.id, s.name FROM agent_sessions a LEFT JOIN project_sources s ON s.id = a.source_id",
        )
    )
    assert sources == {"main": "app", "worktree": "app", "subfolder": "app", "vault": None, "missing": None}
    columns = {r[1] for r in _rows(home, "PRAGMA table_info(agent_sessions)")}
    assert {"project_id", "source_id"} <= columns and not {"project", "cwd_label"} & columns
    # The active tab survives the table being rebuilt.
    assert load_project_state("demo")["active_agent_session"] == "worktree"
    labels = {r["id"]: r["cwd_label"] for r in load_session_history("demo")}
    assert labels == {"main": "app", "worktree": "app:feature", "subfolder": "app", "vault": "vault", "missing": "gone"}
    assert [r["project"] for r in open_session_records("demo")] == ["demo"] * 5


def test_sessions_follow_their_project_and_source(home: Path, tmp_path: Path):
    reg = Registry()
    for slug in ("keep", "drop"):
        reg.upsert(ProjectEntry(slug=slug, name=slug, vault_path=tmp_path / f"{slug}-vault"))
        reg.add_source(slug, "app", _repo(tmp_path / f"{slug}-app"))
        reg.add_source(slug, "lib", _repo(tmp_path / f"{slug}-lib"))
        _session(slug, f"{slug}-app", tmp_path / f"{slug}-app", "app")
        _session(slug, f"{slug}-lib", tmp_path / f"{slug}-lib", "lib")
        _session(slug, f"{slug}-agy", tmp_path / f"{slug}-app", "app", preset="agy")
        agent_log_path(f"{slug}-agy").parent.mkdir(parents=True, exist_ok=True)
        agent_log_path(f"{slug}-agy").write_text("for conversation ...")

    # Removing a source keeps its sessions, without a source.
    reg.remove_source("keep", "lib")
    assert _rows(home, "SELECT source_id IS NULL FROM agent_sessions WHERE id = 'keep-lib'") == [(1,)]
    assert _rows(home, "SELECT source_id IS NULL FROM agent_sessions WHERE id = 'keep-app'") == [(0,)]

    # Removing a project deletes its sessions and their Antigravity logs.
    reg.remove("drop")
    assert {r[0] for r in _rows(home, "SELECT id FROM agent_sessions")} == {"keep-app", "keep-lib", "keep-agy"}
    assert not agent_log_path("drop-agy").exists()
    assert agent_log_path("keep-agy").exists()


def test_labels_follow_the_branch_a_worktree_is_on(home: Path, tmp_path: Path):
    reg = Registry()
    app = _repo(tmp_path / "app")
    worktree = (tmp_path / "wt").resolve()
    _git("-C", str(app), "worktree", "add", "-q", "-b", "first", str(worktree))
    reg.upsert(ProjectEntry(slug="demo", name="demo", vault_path=tmp_path / "vault"))
    reg.add_source("demo", "app", app)
    _session("demo", "rec", worktree, "app")
    assert load_session_history("demo")[0]["cwd_label"] == "app:first"
    _git("-C", str(worktree), "checkout", "-q", "-b", "second")
    terminal._labels_cache.clear()  # labels are cached for a few seconds
    assert load_session_history("demo")[0]["cwd_label"] == "app:second"


def test_a_session_records_the_source_it_runs_in(home: Path, tmp_path: Path):
    reg = Registry()
    app = _repo(tmp_path / "app")
    reg.upsert(ProjectEntry(slug="demo", name="demo", vault_path=tmp_path / "vault"))
    reg.add_source("demo", "app", app)
    entry = reg.get("demo")
    path, label, source = terminal.resolve_project_cwd_source(entry, "app")
    assert (path, label, source) == (app, "app", "app")
    assert terminal.resolve_project_cwd_source(entry, str(app / "sub"))[2] == "app"
    assert terminal.resolve_project_cwd(entry, "vault") == ((tmp_path / "vault").resolve(), "vault")
    _session("demo", "rec", app, source)
    assert _rows(home, "SELECT s.name FROM agent_sessions a JOIN project_sources s ON s.id = a.source_id") == [
        ("app",)
    ]
    with pytest.raises(Exception, match="not registered"):
        _session("missing", "rec2", app)
