"""Tests for the web UI's server-side screen state."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "dusk-home"
    monkeypatch.setenv("DUSK_HOME", str(home))
    return home


@pytest.fixture
def client(home: Path, tmp_path: Path):
    reg = Registry()
    for name in ("alpha", "beta"):
        source = tmp_path / f"{name}-repo"
        source.mkdir()
        init_project(reg, name=name, sources={"app": source}, init_git=False, auto_detect_source=False)
    with TestClient(create_app(registry=reg)) as test_client:
        yield test_client


CODE = {
    "repo": "app",
    "worktreeByRepo": {"app": "/tmp/app"},
    "fileByWorktree": {"app::/tmp/app": "src/main.py"},
    "expandedByWorktree": {"app::/tmp/app": ["src", "src/lib"]},
    "sidebarTab": "changes",
    "diffBase": "tracked",
    "viewMode": "diff",
}


def test_global_state_round_trip(client: TestClient, home: Path):
    assert client.get("/api/ui-state").json() == {}
    res = client.put("/api/ui-state/agent_panel", json={"open": True, "width": 640})
    assert res.status_code == 200, res.text
    assert client.get("/api/ui-state").json() == {"agent_panel": {"open": True, "width": 640}}
    with sqlite3.connect(home / "dusk.db") as conn:
        row = conn.execute("SELECT agent_panel_open, agent_panel_width FROM app_ui").fetchone()
        assert conn.execute("SELECT count(*) FROM ui_state WHERE scope = ''").fetchone() == (0,)
    assert row == (1, 640)


def test_side_panel_is_kept_with_the_agent_panel(client: TestClient):
    res = client.put("/api/ui-state/side_panel", json={"width": 300, "collapsed": True})
    assert res.status_code == 200, res.text
    client.put("/api/ui-state/agent_panel", json={"open": False})
    assert client.get("/api/ui-state").json() == {
        "agent_panel": {"open": False},
        "side_panel": {"width": 300, "collapsed": True},
    }
    # A PUT replaces the section: a field left out is cleared.
    client.put("/api/ui-state/side_panel", json={"collapsed": False})
    assert client.get("/api/ui-state").json()["side_panel"] == {"collapsed": False}
    assert client.put("/api/ui-state/side_panel", json={"width": "wide"}).status_code == 400


def test_project_sections_are_separate_per_project(client: TestClient, home: Path):
    assert client.put("/api/projects/alpha/ui-state/code", json=CODE).status_code == 200
    res = client.put("/api/projects/alpha/ui-state/agent", json={"active_record": "abc123"})
    assert res.status_code == 200, res.text
    assert client.get("/api/projects/alpha/ui-state").json() == {
        "code": CODE,
        "agent": {"active_record": "abc123"},
    }
    assert client.get("/api/projects/beta/ui-state").json() == {}
    # Replacing one section keeps the other.
    client.put("/api/projects/alpha/ui-state/code", json={"repo": "app"})
    assert client.get("/api/projects/alpha/ui-state").json()["agent"] == {"active_record": "abc123"}


@pytest.mark.parametrize(
    ("url", "body"),
    [
        ("/api/ui-state/agent_panel", {"open": "yes"}),
        ("/api/ui-state/agent_panel", {"width": -5}),
        ("/api/ui-state/agent_panel", {"width": True}),
        ("/api/ui-state/agent_panel", {"colour": "red"}),
        ("/api/ui-state/agent_panel", ["open"]),
        ("/api/ui-state/unknown", {}),
        ("/api/projects/alpha/ui-state/code", {"sidebarTab": "other"}),
        ("/api/projects/alpha/ui-state/code", {"expandedByWorktree": {"k": "src"}}),
        ("/api/projects/alpha/ui-state/code", {"fileByWorktree": {"k": 3}}),
        ("/api/projects/alpha/ui-state/agent", {"active_record": 7}),
        ("/api/projects/alpha/ui-state/settings", {}),
    ],
)
def test_rejects_invalid_state(client: TestClient, url: str, body: object):
    assert client.put(url, json=body).status_code == 400


def test_rejects_oversized_state_and_unknown_projects(client: TestClient):
    huge = {"expandedByWorktree": {"k": ["x" * 1000] * 300}}
    assert client.put("/api/projects/alpha/ui-state/code", json=huge).status_code == 400
    assert client.get("/api/projects/nope/ui-state").status_code == 404
    assert client.put("/api/projects/nope/ui-state/code", json={}).status_code == 404


def test_ignores_damaged_rows(client: TestClient, home: Path):
    client.get("/api/ui-state")  # creates the database
    with sqlite3.connect(home / "dusk.db") as conn:
        conn.executemany(
            "INSERT INTO ui_state (scope, section, value, updated_at) VALUES (?, ?, ?, 'x')",
            [
                ("alpha", "code", json.dumps({"sidebarTab": "bad"})),
                ("alpha", "agent", json.dumps({"active_record": "s1"})),
                ("", "agent_panel", "not json"),
            ],
        )
    assert client.get("/api/projects/alpha/ui-state").json() == {"agent": {"active_record": "s1"}}
    assert client.get("/api/ui-state").json() == {}
    assert client.put("/api/ui-state/agent_panel", json={"open": False}).status_code == 200


def test_imports_state_files_from_earlier_versions(home: Path, tmp_path: Path):
    (home / "ui-state").mkdir(parents=True)
    (home / "ui-state.json").write_text(json.dumps({"agent_panel": {"open": True, "width": 700}}))
    (home / "ui-state" / "alpha.json").write_text(json.dumps({"code": {"repo": "app"}}))
    (home / "sessions").mkdir()
    (home / "sessions" / "alpha.json").write_text(
        json.dumps(
            {
                "version": 1,
                "project": "alpha",
                "sessions": [
                    {
                        "id": "rec-1",
                        "project": "alpha",
                        "preset": "claude",
                        "preset_label": "Claude Code",
                        "name": "Fix login",
                        "cwd": str(tmp_path),
                        "cwd_label": "app",
                        "cli_session_id": "rec-1",
                        "resumable": True,
                        "created_at": "2026-12-01T00:00:00+00:00",
                        "last_used_at": "2026-12-02T00:00:00+00:00",
                    }
                ],
            }
        )
    )
    from dusk.ui.terminal import load_session_history
    from dusk.ui.ui_state import load_global_state, load_project_state

    assert load_global_state() == {"agent_panel": {"open": True, "width": 700}}
    assert load_project_state("alpha") == {"code": {"repo": "app"}}
    history = load_session_history("alpha")
    assert [(r["id"], r["name"], r["resumable"], r["open"]) for r in history] == [
        ("rec-1", "Fix login", True, False)
    ]
    # The files are left in place, and importing happens only once.
    assert (home / "ui-state.json").is_file()
    (home / "ui-state.json").write_text(json.dumps({"agent_panel": {"open": False}}))
    assert load_global_state() == {"agent_panel": {"open": True, "width": 700}}
