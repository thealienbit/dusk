"""Runtime services in Dusk's database (migration 0006): import, foreign keys, and removal."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import time
from pathlib import Path

import pytest

from dusk.cli import main as cli_main
from dusk.db import session
from dusk.registry import ProjectEntry, Registry
from dusk.runtime import records
from dusk.runtime.processes import process_table, running_services, service_processes


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "dusk-home"
    monkeypatch.setenv("DUSK_HOME", str(home))
    return home


@pytest.fixture
def sleeper():
    procs: list[subprocess.Popen[bytes]] = []

    def start() -> int:
        proc = subprocess.Popen(["sleep", "300"], start_new_session=True)
        procs.append(proc)
        return proc.pid

    yield start
    for proc in procs:
        proc.kill()
        proc.wait()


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


def test_state_and_pid_files_are_imported_and_still_recognised(home: Path, tmp_path: Path, sleeper):
    app = _repo(tmp_path / "app")
    worktree = (tmp_path / "app-feature").resolve()
    _git("-C", str(app), "worktree", "add", "-q", "-b", "feature", str(worktree))
    home.mkdir(parents=True)
    (home / "registry.json").write_text(
        json.dumps({"projects": {"demo": {"vault_path": str(tmp_path / "v"), "sources": {"app": str(app)}}}})
    )
    runtime = home / "runtime" / "demo"
    (runtime / "pids").mkdir(parents=True)
    (runtime / "state.json").write_text(
        json.dumps({"worktrees": {"api": str(worktree), "web": str(app), "gone": str(tmp_path / "gone")}})
    )
    running = sleeper()
    (runtime / "pids" / "api.pid").write_text(f"{running}\n")
    # A PID recorded an hour before its process started: the PID was reused by a stranger.
    stranger = sleeper()
    (runtime / "pids" / "web.pid").write_text(f"{stranger}\n")
    an_hour_ago = time.time() - 3600
    os.utime(runtime / "pids" / "web.pid", (an_hour_ago, an_hour_ago))
    recorded = (runtime / "pids" / "api.pid").stat().st_mtime
    # Another DUSK_HOME's project, not registered here, is not imported.
    (home / "runtime" / "other" / "pids").mkdir(parents=True)
    (home / "runtime" / "other" / "pids" / "x.pid").write_text("1\n")

    with session():  # runs the migrations
        pass

    assert records.read_pid("demo", "api") == (running, recorded)
    assert records.saved_worktree_path("demo", "api") == str(worktree)
    sources = dict(
        _rows(
            home,
            "SELECT r.service, s.name FROM runtime_services r LEFT JOIN project_sources s ON s.id = r.source_id",
        )
    )
    assert sources == {"api": "app", "web": "app", "gone": None}
    table = process_table()
    assert running in service_processes("demo", "api", table)
    assert service_processes("demo", "web", table) == set()
    assert running_services("demo") == ["api"]
    assert [(p, s) for p, s, _, _ in records.all_pids()] == [("demo", "api"), ("demo", "web")]
    # The files are left in place.
    assert (runtime / "state.json").is_file() and (runtime / "pids" / "api.pid").is_file()
    imported = json.loads(_rows(home, "SELECT value FROM meta WHERE key = 'imported_files'")[0][0])
    assert str(runtime / "pids" / "api.pid") in imported


def test_runtime_rows_follow_their_project_and_source(home: Path, tmp_path: Path):
    reg = Registry()
    for slug in ("keep", "drop"):
        reg.upsert(ProjectEntry(slug=slug, name=slug, vault_path=tmp_path / slug))
        reg.add_source(slug, "app", _repo(tmp_path / f"{slug}-app"))
        records.record_pid(slug, "api", 12345, worktree=tmp_path / f"{slug}-app", source="app")
    reg.remove_source("keep", "app")
    assert _rows(home, "SELECT p.slug, r.source_id FROM runtime_services r JOIN projects p ON p.id = r.project_id ORDER BY 1") == [
        ("drop", 2),
        ("keep", None),
    ]
    assert records.saved_worktree_path("keep", "api") == str((tmp_path / "keep-app").resolve())
    reg.remove("drop")
    assert [p for p, *_ in records.all_pids()] == ["keep"]
    records.clear_pid("keep", "api")
    assert records.read_pid("keep", "api") is None and records.services_with_pids("keep") == []


def test_a_project_with_running_services_is_not_removed(home: Path, tmp_path: Path, sleeper, capsys):
    reg = Registry()
    reg.upsert(ProjectEntry(slug="demo", name="demo", vault_path=tmp_path / "v"))
    records.record_pid("demo", "api", sleeper())
    assert cli_main(["projects", "remove", "demo"]) == 1
    assert "still running: api" in capsys.readouterr().err
    assert reg.exists("demo")
    # A recorded PID whose process has gone does not block it.
    records.record_pid("demo", "api", 999_999, recorded_at=time.time() - 3600)
    assert cli_main(["projects", "remove", "demo"]) == 0
    assert not reg.exists("demo")
