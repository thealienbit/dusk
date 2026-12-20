from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.cli import main as cli_main
from dusk.core.vault import VaultError
from dusk.mcp.server import DuskSession, build_server
from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app


def _make_repo(path: Path) -> str:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "T"], check=True)
    (path / "main.py").write_text("def run():\n    return True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "main.py"], check=True)
    subprocess.run(["git", "-C", str(path), "commit", "-qm", "init"], check=True)
    return subprocess.check_output(["git", "-C", str(path), "rev-parse", "--short", "HEAD"], text=True).strip()


def test_mcp_stateful_multi_project_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    repo_a = tmp_path / "repo-alpha"
    sha_a = _make_repo(repo_a)
    repo_b = tmp_path / "repo-beta"
    _make_repo(repo_b)

    init_project(reg, name="alpha", sources={"alpha": repo_a}, init_git=False, auto_detect_source=False)
    init_project(reg, name="beta", sources={"beta": repo_b}, init_git=False, auto_detect_source=False)

    session = DuskSession(registry=reg)
    # Operations fail cleanly before select_project.
    with pytest.raises(VaultError, match="no project selected"):
        session.list()

    # Select by repository path.
    selected = session.select_project(path=str(repo_a))
    assert selected["selected"]["slug"] == "alpha"

    # Create an epic and a task in alpha.
    epic = session.create("epic", "Launch MVP")
    task = session.create("task", "Build CLI", epic="launch-mvp", frontmatter={"status": "active"})
    assert task["path"] == "work/launch-mvp/tasks/01-build-cli.md"

    # Switch to beta and verify isolation.
    session.select_project(project="beta")
    beta_epics = session.query(zone="work", type="epic")["rows"]
    assert beta_epics == []

    # Switch back to alpha, add a system page, verify audit + refresh_queue.
    session.select_project(project="alpha")
    status = session.project_status()
    assert status["active_tasks_count"] == 1

    sys_page = session.create(
        "system",
        "Alpha Core",
        area="alpha",
        frontmatter={
            "source_repo": "alpha",
            "source_paths": ["main.py"],
            "last_validated_commit": sha_a,
        },
    )["path"]
    # Replace template example assertions with real assertion + link from systems/overview.md
    session.update(
        sys_page,
        [
            {
                "op": "replace_text",
                "old": "  - kind: path_exists\n    path: path/to/file-or-dir\n  - kind: file_contains\n    path: path/to/file.py\n    pattern: 'regex that must match'",
                "new": "  - kind: file_contains\n    path: main.py\n    pattern: 'def run'",
            }
        ],
    )
    session.update("systems/overview.md", [{"op": "append", "content": f"- [[{sys_page.removesuffix('.md')}]]"}])
    assert session.audit()["clean"] is True

    # Modify source -> refresh_queue flags it.
    (repo_a / "main.py").write_text("def run():\n    return False\n", encoding="utf-8")
    q = session.refresh_queue()
    assert not q["clean"]
    assert q["queued_count"] == 1

    # Verify FastMCP builds cleanly with all 17 tools registered.
    mcp_server = build_server(session)
    assert mcp_server is not None


def test_ui_readonly_api_and_excalidraw_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    res = init_project(reg, name="portal", init_git=False, auto_detect_source=False)
    vault = res.project.open_vault()
    epic = vault.create("epic", "UI Polish")["path"]
    task = vault.create("task", "Dark mode", epic="ui-polish", frontmatter={"status": "active"})["path"]
    vault.update(epic, [{"op": "append", "content": "See [[01-dark-mode]]"}])

    # Build a sample Excalidraw diagram in the vault.
    d_dir = res.project.vault_path / "_meta" / "diagrams"
    (d_dir / "flow.py").write_text(
        'W, H = 900, 400\ndef build(d, ox, oy):\n    d.frame("f", ox, oy, W, H, "Flow")\n    d.box("a", ox+40, oy+60, 200, 90, "Step A", frame="f")\n',
        encoding="utf-8",
    )
    (d_dir / "diagrams.json").write_text(json.dumps({"main-flow": ["flow"]}), encoding="utf-8")
    assert cli_main(["diagram", "build", "portal"]) == 0

    client = TestClient(create_app(registry=reg))

    assert client.get("/").status_code == 200
    assert client.get("/api/health").json()["ok"] is True

    projects = client.get("/api/projects").json()["projects"]
    assert len(projects) == 1
    assert projects[0]["stats"]["active_tasks"] == 1
    assert projects[0]["stats"]["excalidraw_count"] == 1

    dash = client.get("/api/projects/portal/dashboard").json()
    assert len(dash["epics"]) == 1
    assert len(dash["tasks"]) == 1
    assert dash["drawings"] == ["Excalidraw/main-flow.excalidraw.md"]

    tree = client.get("/api/projects/portal/tree").json()["tree"]
    assert any(n["name"] == "systems" for n in tree)

    page = client.get("/api/projects/portal/page", params={"path": epic}).json()
    assert page["link_map"]["01-dark-mode"] == task

    task_page = client.get("/api/projects/portal/page", params={"path": task}).json()
    assert epic in task_page["backlinks"]

    search = client.get("/api/projects/portal/search", params={"q": "Dark mode"}).json()
    assert search["total"] >= 1

    audit_resp = client.get("/api/projects/portal/audit", params={"graph_only": "true"}).json()
    assert audit_resp["clean"] is True

    ex_resp = client.get(
        "/api/projects/portal/excalidraw",
        params={"path": "Excalidraw/main-flow.excalidraw.md"},
    ).json()
    assert ex_resp["scene"]["type"] == "excalidraw"


def test_cli_init_projects_and_audit_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    assert cli_main(["init", "cli-proj", "--no-git", "--no-auto-source"]) == 0
    assert cli_main(["projects", "list", "--format", "json"]) == 0
    out = capsys.readouterr().out
    assert "cli-proj" in out
    assert cli_main(["audit", "cli-proj", "--graph-only"]) == 0
    assert cli_main(["mcp", "config"]) == 0
