"""The web UI's screen state: Dusk-wide layout, and each project's and mode's state."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app
from dusk.ui.state.code import load_code_state
from dusk.ui.state.project import load_project_state
from dusk.ui.terminal import record_agent_session
from test_db import PHASE_1_SQL


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "dusk-home"
    monkeypatch.setenv("DUSK_HOME", str(home))
    return home


@pytest.fixture
def client(home: Path, tmp_path: Path):
    reg = Registry()
    for name in ("alpha", "beta"):
        sources = {}
        for repo in ("app", "lib"):
            source = tmp_path / f"{name}-{repo}"
            source.mkdir()
            sources[repo] = source
        init_project(reg, name=name, sources=sources, init_git=False, auto_detect_source=False)
    with TestClient(create_app(registry=reg)) as test_client:
        yield test_client


def _rows(home: Path, sql: str) -> list[tuple]:
    with sqlite3.connect(home / "dusk.db") as conn:
        return conn.execute(sql).fetchall()


def _session(project: str, record_id: str, tmp_path: Path) -> None:
    record_agent_session(
        project,
        record_id=record_id,
        preset="claude",
        preset_label="Claude Code",
        name="",
        cwd=str(tmp_path),
        cli_session_id=None,
        resumable=False,
    )


CODE = {
    "repo": "app",
    "worktreeByRepo": {"app": "/tmp/app-wt", "lib": "default"},
    "fileByWorktree": {"app::/tmp/app-wt": "src/main.py", "lib::default": "README.md"},
    "expandedByWorktree": {"app::/tmp/app-wt": ["src", "src/lib"], "lib::default": ["docs"]},
    "sidebarTab": "changes",
    "diffBase": "tracked",
    "viewMode": "diff",
}


# --- Dusk-wide layout ---------------------------------------------------------------


def test_layout_round_trip(client: TestClient, home: Path):
    assert client.get("/api/ui-state").json() == {}
    res = client.put("/api/ui-state/agent_panel", json={"open": True, "width": 640})
    assert res.status_code == 200, res.text
    client.put("/api/ui-state/side_panel", json={"width": 300, "collapsed": True})
    assert client.get("/api/ui-state").json() == {
        "agent_panel": {"open": True, "width": 640},
        "side_panel": {"width": 300, "collapsed": True},
    }
    assert _rows(home, "SELECT agent_panel_open, agent_panel_width FROM app_ui") == [(1, 640)]
    # A PUT replaces the section: a field left out is cleared.
    client.put("/api/ui-state/side_panel", json={"collapsed": False})
    assert client.get("/api/ui-state").json()["side_panel"] == {"collapsed": False}


# --- project and mode state ---------------------------------------------------------


def test_project_state(client: TestClient, tmp_path: Path):
    assert client.get("/api/projects/alpha/state").json() == {"mode": None, "active_agent_session": None}
    _session("alpha", "rec-a", tmp_path)
    _session("beta", "rec-b", tmp_path)
    res = client.put("/api/projects/alpha/state", json={"mode": "code", "active_agent_session": "rec-a"})
    assert res.json() == {"mode": "code", "active_agent_session": "rec-a"}
    # Sending one field keeps the other.
    client.put("/api/projects/alpha/state", json={"mode": "runtime"})
    assert client.get("/api/projects/alpha/state").json() == {"mode": "runtime", "active_agent_session": "rec-a"}
    # Another project's session, or a missing one, is not remembered.
    assert client.put("/api/projects/alpha/state", json={"active_agent_session": "rec-b"}).json()[
        "active_agent_session"
    ] is None
    assert client.put("/api/projects/alpha/state", json={"active_agent_session": "gone"}).json()[
        "active_agent_session"
    ] is None
    assert client.get("/api/projects/beta/state").json()["mode"] is None


def test_active_agent_session_is_cleared_when_the_session_is_deleted(client: TestClient, tmp_path: Path):
    from dusk.ui.terminal import delete_agent_session_record

    _session("alpha", "rec-a", tmp_path)
    client.put("/api/projects/alpha/state", json={"active_agent_session": "rec-a"})
    assert delete_agent_session_record("alpha", "rec-a")
    assert client.get("/api/projects/alpha/state").json()["active_agent_session"] is None


def test_docs_history_round_trip_and_limit(client: TestClient, home: Path):
    empty = {"current_page": None, "back": [], "forward": []}
    assert client.get("/api/projects/alpha/docs-state").json() == empty
    state = {"current_page": "c.md", "back": ["b.md", "a.md"], "forward": ["d.md"]}
    assert client.put("/api/projects/alpha/docs-state", json=state).json() == state
    assert client.get("/api/projects/alpha/docs-state").json() == state
    # At most 50 each, newest first: the oldest are dropped.
    many = [f"p{i}.md" for i in range(60)]
    res = client.put("/api/projects/alpha/docs-state", json={"current_page": "x.md", "back": many, "forward": []})
    assert res.json()["back"] == many[:50]
    assert client.get("/api/projects/alpha/docs-state").json()["back"] == many[:50]
    assert _rows(home, "SELECT count(*) FROM docs_history") == [(50,)]
    assert client.get("/api/projects/beta/docs-state").json() == empty


def test_code_state_round_trip(client: TestClient, home: Path):
    assert client.get("/api/projects/alpha/code-state").json() == {}
    res = client.put("/api/projects/alpha/code-state", json=CODE)
    assert res.status_code == 200, res.text
    assert client.get("/api/projects/alpha/code-state").json() == CODE
    assert _rows(home, "SELECT count(*) FROM code_expanded_dirs") == [(3,)]
    # Replaced whole; a repository that isn't a source is ignored.
    client.put(
        "/api/projects/alpha/code-state",
        json={"repo": "gone", "fileByWorktree": {"gone::default": "x.py", "app::default": "a.py"}},
    )
    assert client.get("/api/projects/alpha/code-state").json() == {"fileByWorktree": {"app::default": "a.py"}}
    assert _rows(home, "SELECT count(*) FROM code_expanded_dirs") == [(0,)]
    assert client.get("/api/projects/beta/code-state").json() == {}


def test_code_state_keeps_the_newest_50_worktrees_per_source(client: TestClient):
    files = {f"app::/wt/{i}": f"f{i}.py" for i in range(60)}
    files["lib::default"] = "keep.py"
    client.put("/api/projects/alpha/code-state", json={"fileByWorktree": files})
    kept = client.get("/api/projects/alpha/code-state").json()["fileByWorktree"]
    assert [k for k in kept if k.startswith("app::")] == [f"app::/wt/{i}" for i in range(10, 60)]
    assert kept["lib::default"] == "keep.py"


def test_diagrams_state(client: TestClient):
    assert client.get("/api/projects/alpha/diagrams-state").json() == {"open_drawing": None}
    res = client.put("/api/projects/alpha/diagrams-state", json={"open_drawing": "Excalidraw/flow.excalidraw.md"})
    assert res.json() == {"open_drawing": "Excalidraw/flow.excalidraw.md"}
    assert client.get("/api/projects/alpha/diagrams-state").json()["open_drawing"] == "Excalidraw/flow.excalidraw.md"
    assert client.get("/api/projects/beta/diagrams-state").json() == {"open_drawing": None}
    client.put("/api/projects/alpha/diagrams-state", json={"open_drawing": None})
    assert client.get("/api/projects/alpha/diagrams-state").json() == {"open_drawing": None}


def test_runtime_view(client: TestClient):
    assert client.get("/api/projects/alpha/runtime-view").json() == {"selected_log": None, "filter": None}
    client.put("/api/projects/alpha/runtime-view", json={"selected_log": "api", "filter": "error"})
    assert client.get("/api/projects/alpha/runtime-view").json() == {"selected_log": "api", "filter": "error"}
    assert client.get("/api/projects/beta/runtime-view").json()["selected_log"] is None


@pytest.mark.parametrize(
    ("url", "body"),
    [
        ("/api/ui-state/agent_panel", {"open": "yes"}),
        ("/api/ui-state/agent_panel", {"width": -5}),
        ("/api/ui-state/agent_panel", {"width": True}),
        ("/api/ui-state/agent_panel", {"colour": "red"}),
        ("/api/ui-state/agent_panel", ["open"]),
        ("/api/ui-state/unknown", {}),
        ("/api/projects/alpha/state", {"mode": "settings"}),
        ("/api/projects/alpha/state", {"active_agent_session": 7}),
        ("/api/projects/alpha/state", {"colour": "red"}),
        ("/api/projects/alpha/docs-state", {"back": "a.md"}),
        ("/api/projects/alpha/docs-state", {"back": [""]}),
        ("/api/projects/alpha/docs-state", {"forward": [3]}),
        ("/api/projects/alpha/code-state", {"sidebarTab": "other"}),
        ("/api/projects/alpha/code-state", {"expandedByWorktree": {"k": "src"}}),
        ("/api/projects/alpha/code-state", {"fileByWorktree": {"k": 3}}),
        ("/api/projects/alpha/runtime-view", {"filter": 3}),
        ("/api/projects/alpha/diagrams-state", {"open_drawing": 3}),
        ("/api/projects/alpha/diagrams-state", {"drawing": "x"}),
    ],
)
def test_rejects_invalid_state(client: TestClient, url: str, body: object):
    assert client.put(url, json=body).status_code == 400


def test_rejects_oversized_state_and_unknown_projects(client: TestClient):
    huge = {"expandedByWorktree": {"app::default": ["x" * 1000] * 300}}
    assert client.put("/api/projects/alpha/code-state", json=huge).status_code == 400
    for name in ("state", "docs-state", "code-state", "runtime-view", "diagrams-state"):
        assert client.get(f"/api/projects/nope/{name}").status_code == 404
        assert client.put(f"/api/projects/nope/{name}", json={}).status_code == 404


def test_removing_a_project_or_source_removes_its_state(client: TestClient, home: Path, tmp_path: Path):
    for slug in ("alpha", "beta"):
        _session(slug, f"rec-{slug}", tmp_path)
        client.put(f"/api/projects/{slug}/state", json={"mode": "docs", "active_agent_session": f"rec-{slug}"})
        client.put(f"/api/projects/{slug}/docs-state", json={"current_page": "a.md", "back": ["b.md"]})
        client.put(f"/api/projects/{slug}/code-state", json=CODE)
        client.put(f"/api/projects/{slug}/runtime-view", json={"selected_log": "api"})
        client.put(f"/api/projects/{slug}/diagrams-state", json={"open_drawing": "a.excalidraw.md"})
    tables = ["project_ui", "docs_state", "docs_history", "code_state", "code_source_state",
              "code_worktree_state", "code_expanded_dirs", "runtime_view_state", "diagrams_state"]
    counts = lambda: {t: _rows(home, f"SELECT count(*) FROM {t}")[0][0] for t in tables}  # noqa: E731
    before = counts()

    Registry().remove_source("alpha", "lib")
    state = client.get("/api/projects/alpha/code-state").json()
    assert "lib" not in state["worktreeByRepo"] and "lib::default" not in state["fileByWorktree"]

    Registry().remove("beta")
    after = counts()
    assert after["project_ui"] == 1 and after["docs_history"] == 1 and after["runtime_view_state"] == 1
    assert after["diagrams_state"] == 1
    # alpha lost lib's rows; beta lost everything.
    assert after["code_worktree_state"] == before["code_worktree_state"] // 2 - 1
    assert after["code_expanded_dirs"] == before["code_expanded_dirs"] // 2 - 1


# --- conversion of phase 1's ui_state (migration 0004) ------------------------------


def test_phase_1_screen_state_is_converted(home: Path, tmp_path: Path):
    home.mkdir(parents=True)
    vault = tmp_path / "vault"
    (home / "registry.json").write_text(
        json.dumps(
            {
                "projects": {
                    "alpha": {
                        "vault_path": str(vault),
                        "sources": {"app": str(tmp_path / "app"), "lib": str(tmp_path / "lib")},
                    }
                }
            }
        )
    )
    code = dict(CODE)
    code["fileByWorktree"] = {**CODE["fileByWorktree"], "removed::default": "x.py"}
    with sqlite3.connect(home / "dusk.db") as conn:
        conn.executescript(PHASE_1_SQL)
        conn.execute(
            "INSERT INTO agent_sessions (id, project, preset, preset_label, cwd, created_at, "
            "last_used_at) VALUES ('rec-1', 'alpha', 'claude', 'Claude', '/x', 'x', 'x')"
        )
        conn.executemany(
            "INSERT INTO ui_state VALUES (?, ?, ?, 'x')",
            [
                ("alpha", "code", json.dumps(code)),
                ("alpha", "agent", json.dumps({"active_record": "rec-1"})),
                ("gone", "code", json.dumps({"repo": "app"})),
                ("", "agent_panel", json.dumps({"open": True})),
            ],
        )

    assert load_code_state("alpha") == CODE
    assert load_project_state("alpha") == {"mode": None, "active_agent_session": "rec-1"}
    tables = {r[0] for r in _rows(home, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "ui_state" not in tables and "project_ui" in tables
    assert _rows(home, "SELECT agent_panel_open FROM app_ui") == [(1,)]
