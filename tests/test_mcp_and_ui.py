from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError

from dusk.cli import main as cli_main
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


def _call(server: Any, tool: str, **arguments: Any) -> dict[str, Any]:
    return asyncio.run(server.call_tool(tool, arguments)).structured_content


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

    server = build_server(DuskSession(registry=reg))
    # Operations fail cleanly before select_project.
    with pytest.raises(ToolError, match="no project selected"):
        _call(server, "list")

    # Select by repository path.
    selected = _call(server, "select_project", path=str(repo_a))
    assert selected["selected"]["slug"] == "alpha"

    # Create an epic and a task in alpha.
    epic = _call(server, "create", type="epic", title="Launch MVP")
    task = _call(
        server, "create", type="task", title="Build CLI", epic="launch-mvp", frontmatter={"status": "active"}
    )
    assert task["path"] == "work/launch-mvp/tasks/01-build-cli.md"

    # Switch to beta and verify isolation.
    _call(server, "select_project", project="beta")
    beta_epics = _call(server, "query", zone="work", type="epic")["rows"]
    assert beta_epics == []

    # Switch back to alpha, add a system page, verify audit + refresh_queue.
    _call(server, "select_project", project="alpha")
    status = _call(server, "project_status")
    assert status["active_tasks_count"] == 1

    sys_page = _call(
        server,
        "create",
        type="system",
        title="Alpha Core",
        area="alpha",
        frontmatter={
            "source_repo": "alpha",
            "source_paths": ["main.py"],
            "last_validated_commit": sha_a,
        },
    )["path"]
    # Replace template example assertions with real assertion + link from systems/overview.md
    _call(
        server,
        "update",
        path=sys_page,
        ops=[
            {
                "op": "replace_text",
                "old": "  - kind: path_exists\n    path: path/to/file-or-dir\n  - kind: file_contains\n    path: path/to/file.py\n    pattern: 'regex that must match'",
                "new": "  - kind: file_contains\n    path: main.py\n    pattern: 'def run'",
            }
        ],
    )
    _call(
        server,
        "update",
        path="systems/overview.md",
        ops=[{"op": "append", "content": f"- [[{sys_page.removesuffix('.md')}]]"}],
    )
    assert _call(server, "audit")["clean"] is True

    # Uncommitted WIP does not cause false drift against the tracked branch (`main`).
    (repo_a / "main.py").write_text("def run():\n    return False\n", encoding="utf-8")
    assert _call(server, "refresh_queue")["clean"] is True

    # Committing to the tracked branch (`main`) triggers refresh_queue.
    subprocess.run(["git", "-C", str(repo_a), "add", "main.py"], check=True)
    subprocess.run(["git", "-C", str(repo_a), "commit", "-qm", "update run"], check=True)
    q = _call(server, "refresh_queue")
    assert not q["clean"]
    assert q["queued_count"] == 1

    # All 21 tools are registered.
    assert len(asyncio.run(server.list_tools())) == 21


def _demo_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> DuskSession:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    init_project(reg, name="demo", init_git=False, auto_detect_source=False)
    return DuskSession(registry=reg)


# "legacy" is the initialize handshake that older agents use.
@pytest.mark.parametrize("mode", ["legacy", "auto"])
def test_mcp_serves_older_and_newer_clients(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    session = _demo_session(tmp_path, monkeypatch)

    async def run() -> None:
        async with Client(build_server(session), mode=mode) as client:
            assert "select_project" in {tool.name for tool in (await client.list_tools()).tools}
            result = await client.call_tool("select_project", {"project": "demo"})
            assert not result.is_error
            assert result.structured_content["selected"]["slug"] == "demo"

    asyncio.run(run())


def test_mcp_errors_tell_the_agent_what_to_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _demo_session(tmp_path, monkeypatch)

    async def run() -> None:
        async with Client(build_server(session)) as client:
            result = await client.call_tool("project_status", {})
            assert result.is_error
            assert "call select_project first. Available projects: demo" in result.content[0].text

    asyncio.run(run())


def test_mcp_keeps_every_simultaneous_update(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _demo_session(tmp_path, monkeypatch)
    server = build_server(session)
    _call(server, "select_project", project="demo")
    page = _call(server, "create", type="epic", title="Launch MVP")["path"]

    async def run() -> None:
        async with Client(server) as client:
            results = await asyncio.gather(
                *[
                    client.call_tool(
                        "update", {"path": page, "ops": [{"op": "append", "content": f"line-{i}."}]}
                    )
                    for i in range(20)
                ]
            )
            assert not any(result.is_error for result in results)

    asyncio.run(run())
    body = _call(server, "read", path=page)["content"]
    assert [i for i in range(20) if f"line-{i}." not in body] == []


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
    assert client.get("/projects/portal").status_code == 200
    assert client.get("/projects/portal/page/Home.md").status_code == 200
    assert client.get("/api/nonexistent").status_code == 404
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

    # Create a new blank Excalidraw drawing via UI API and save edited elements back.
    created = client.post("/api/projects/portal/excalidraw", json={"name": "Sketch Board"})
    assert created.status_code == 200
    new_path = created.json()["path"]
    assert new_path == "Excalidraw/sketch-board.excalidraw.md"

    # Duplicate creation is rejected with 409.
    assert client.post("/api/projects/portal/excalidraw", json={"name": "Sketch Board"}).status_code == 409

    # Save updated scene and verify round-trip read.
    updated_scene = {
        "type": "excalidraw",
        "version": 2,
        "elements": [{"id": "abcd1234", "type": "text", "text": "Hello", "originalText": "Hello", "x": 10, "y": 10, "width": 80, "height": 24}],
        "appState": {"viewBackgroundColor": "#ffffff"},
        "files": {},
    }
    saved = client.put("/api/projects/portal/excalidraw", json={"path": new_path, "scene": updated_scene})
    assert saved.status_code == 200
    assert saved.json()["saved"] is True
    reloaded = client.get("/api/projects/portal/excalidraw", params={"path": new_path}).json()["scene"]
    assert reloaded["elements"][0]["text"] == "Hello"

    # Saving outside Excalidraw/ is rejected.
    bad_save = client.put("/api/projects/portal/excalidraw", json={"path": "Home.md", "scene": updated_scene})
    assert bad_save.status_code == 400

    # Add & remove source repositories via UI API.
    src_repo = tmp_path / "portal-backend"
    src_repo.mkdir()
    add_src = client.post(
        "/api/projects/portal/sources",
        json={"name": "portal-backend", "path": str(src_repo), "add_area": True},
    )
    assert add_src.status_code == 200
    assert add_src.json()["added"]["name"] == "portal-backend"
    assert "portal-backend" in add_src.json()["project"]["sources"]
    assert "portal-backend" in (add_src.json()["areas"] or [])

    # Non-existent path is rejected cleanly.
    bad_src = client.post(
        "/api/projects/portal/sources",
        json={"name": "nope", "path": str(tmp_path / "missing-dir")},
    )
    assert bad_src.status_code == 400

    # Delete source repo.
    del_src = client.delete("/api/projects/portal/sources/portal-backend")
    assert del_src.status_code == 200
    assert "portal-backend" not in del_src.json()["project"]["sources"]
    assert client.delete("/api/projects/portal/sources/portal-backend").status_code == 404

    # Folder picker endpoint (mocked native picker).
    import dusk.ui.app as ui_app

    monkeypatch.setattr(ui_app, "_pick_local_folder", lambda _prompt="": "/tmp/picked-repo")
    picked = client.post("/api/system/pick-folder")
    assert picked.status_code == 200
    assert picked.json() == {"path": "/tmp/picked-repo", "cancelled": False}

    monkeypatch.setattr(ui_app, "_pick_local_folder", lambda _prompt="": None)
    cancelled = client.post("/api/system/pick-folder")
    assert cancelled.status_code == 200
    assert cancelled.json() == {"path": None, "cancelled": True}

    # Create a new project directly via UI API with linked sources & custom branch.
    new_src = tmp_path / "svc-api"
    new_src.mkdir()
    created_proj = client.post(
        "/api/projects",
        json={
            "name": "Acme Platform",
            "sources": [{"name": "svc-api", "path": str(new_src), "branch": "develop"}],
            "init_git": False,
        },
    )
    assert created_proj.status_code == 200, created_proj.text
    proj_body = created_proj.json()["project"]
    assert proj_body["slug"] == "acme-platform"
    assert proj_body["source_details"]["svc-api"]["branch"] == "develop"
    assert any(p["slug"] == "acme-platform" for p in client.get("/api/projects").json()["projects"])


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
