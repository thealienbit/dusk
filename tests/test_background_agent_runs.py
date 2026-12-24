"""Running, stopping and resuming autonomous agents, what they report, and keeping their runs out of the
agent panel."""

from __future__ import annotations

import asyncio
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp import Client

from dusk.background_agents import store
from dusk.background_agents.store import create_agent
from dusk.constants import agent_guide_path, agent_task_path
from dusk.mcp.server import build_server
from dusk.registry import ProjectEntry, Registry
from dusk.scaffold import init_project
from dusk.ui import terminal
from dusk.ui.app import create_app

TASK = "Look for celery worker problems."  # words that could make it look like a service
URL = "/api/projects/demo/agents"
CODEX_ID = "0199aaaa-bbbb-4ccc-8ddd-eeeeffff0000"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ProjectEntry:
    """A project, with stand-ins for the CLIs that write down their arguments and wait."""
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(store, "PREDEFINED", {})  # only the agents a test makes
    repo = tmp_path / "app"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    init_project(Registry(), name="demo", sources={"app": repo}, init_git=False, auto_detect_source=False)

    def resolve(preset: Any) -> tuple[str | None, list[str]]:
        script = tmp_path / preset.id
        if not script.exists():
            # Like the real one, Codex reads Ctrl+C as a key, and tells its conversation id as it quits
            waits = "while :; do sleep 0.1; done\n"
            if preset.id == "codex":
                waits = f"stty raw -echo\nhead -c 1 >/dev/null\necho To continue, run: codex resume {CODEX_ID}\n"
            script.write_text(
                "#!/bin/sh\n"
                f'[ "$1" = create-chat ] && echo chat-1 && exit\n'
                f'for a in "$@"; do printf "%s\\n" "$a"; done >> "{tmp_path}/{preset.id}.args"\n'
                f'echo ready >> "{tmp_path}/{preset.id}.args"\necho "hello from {preset.id}"\n{waits}',
                encoding="utf-8",
            )
            script.chmod(0o755)
        return str(script), [str(script)]

    monkeypatch.setattr(terminal, "_resolve_preset_command", resolve)
    return Registry().get("demo")


def _agent(project: ProjectEntry, **changes: Any) -> int:
    settings = {"name": "Celery check", "description": "", "instructions": TASK, "cli": "claude", "folder": "app"}
    return create_agent(project, **{**settings, **changes}).id


def _wait(check: Callable[[], Any]) -> Any:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if found := check():
            return found
        time.sleep(0.05)
    raise AssertionError("it did not happen in time")


def _started(tmp_path: Path, cli: str, times: int = 1) -> str:
    """The arguments the CLI was started with, once it has been started that many times."""
    log = tmp_path / f"{cli}.args"
    return _wait(lambda: log.exists() and log.read_text().count("ready\n") == times and log.read_text())


def _post(client: TestClient, agent: int, action: str) -> dict[str, Any]:
    answer = client.post(f"{URL}/{agent}/{action}")
    assert answer.status_code == 200, answer.text
    return next(a["run"] for a in answer.json()["agents"] if a["id"] == agent)


def _run_of(client: TestClient, agent: int) -> dict[str, Any]:
    return next(a["run"] for a in client.get(URL).json()["agents"] if a["id"] == agent)


@pytest.mark.parametrize("cli", ["claude", "codex", "opencode", "cursor", "agy"])
def test_each_cli_starts_on_its_task_which_stays_off_the_command_line(
    project: ProjectEntry, tmp_path: Path, cli: str
) -> None:
    agent = _agent(project, cli=cli)
    with TestClient(create_app()) as client:
        assert _post(client, agent, "run")["running"]
        args = _started(tmp_path, cli)
    [task] = (tmp_path / "home" / "agent-runs").iterdir()
    assert task.read_text().startswith(f"{TASK}\n\n# Reporting") and f"with run `{task.stem}`" in task.read_text()
    assert "celery" not in args.lower()
    prompt = f"Read `{task}` and do the task in it."
    if cli == "claude":
        # It asks before it reads a file outside its folder, so the task is in what Dusk hands it
        assert "Do the task under \"Your task\"" in args
        assert f"# Your task\n{TASK}" in agent_guide_path(task.stem).read_text()
        assert "--allowedTools\nmcp__dusk__report_agent_run\n--append-system-prompt-file\n" in args
    elif cli in ("opencode", "agy"):
        option = {"opencode": "--prompt", "agy": "--prompt-interactive"}[cli]
        assert f"{option}\n{prompt}\n" in args
    else:
        assert args.endswith(f"{prompt}\nready\n")


def test_a_run_can_be_stopped_and_resumed(project: ProjectEntry, tmp_path: Path) -> None:
    agent = _agent(project)
    with TestClient(create_app()) as client:
        assert client.get(URL).json()["agents"][0]["run"] is None
        first = _post(client, agent, "run")
        _started(tmp_path, "claude")
        assert first["ended_at"] is None and not first["resumable"]
        for refused in (client.post(f"{URL}/{agent}/run"), client.post(f"{URL}/{agent}/resume"), client.delete(f"{URL}/{agent}")):
            assert refused.status_code == 400 and "is running. Stop it first." in refused.json()["detail"]

        with client.websocket_connect(f"/api/projects/demo/terminals/{first['terminal_id']}/ws") as ws:
            assert b"hello from claude" in ws.receive_bytes()
        stopped = _post(client, agent, "stop")
        assert not stopped["running"] and stopped["ended_at"] and stopped["resumable"]
        # Its last output can still be read
        with client.websocket_connect(f"/api/projects/demo/terminals/{stopped['terminal_id']}/ws") as ws:
            assert b"hello from claude" in ws.receive_bytes()
        assert "is not running" in client.post(f"{URL}/{agent}/stop").json()["detail"]

        # An edit counts for the next run, not for the one that goes on
        client.put(f"{URL}/{agent}", json={"version": 1, "instructions": "Something else"})
        again = _post(client, agent, "resume")
        assert again["running"] and again["ended_at"] is None and again["started_at"] == first["started_at"]
        args = _started(tmp_path, "claude", times=2)
        [task] = (tmp_path / "home" / "agent-runs").iterdir()
        assert f"--resume\n{task.stem}\n" in args and args.count("Do the task under") == 1
        assert f"# Your task\n{TASK}" in agent_guide_path(task.stem).read_text()
        gone = client.get(f"/api/projects/demo/terminals/{stopped['terminal_id']}/files")
        assert gone.status_code == 404


def test_runs_stay_out_of_the_panel_also_after_a_restart(project: ProjectEntry, tmp_path: Path) -> None:
    agent = _agent(project)
    panel = "/api/projects/demo/terminals"
    with TestClient(create_app()) as client:
        tab = client.post(panel, json={"preset": "claude", "cwd": "app", "name": "Mine"}).json()["session"]
        _post(client, agent, "run")
        _started(tmp_path, "claude", times=2)
        assert [s["id"] for s in client.get(panel).json()["sessions"]] == [tab["id"]]
        assert [s["name"] for s in client.get(f"{panel}/history").json()["sessions"]] == ["Mine"]

    with TestClient(create_app()) as client:
        [back] = client.get(panel).json()["sessions"]
        assert back["name"] == "Mine" and back["dormant"]
        assert [s["name"] for s in client.get(f"{panel}/history").json()["sessions"]] == ["Mine"]
        run = _run_of(client, agent)
        assert not run["running"] and run["ended_at"] and run["resumable"] and run["terminal_id"] is None
        assert _post(client, agent, "resume")["running"]
        assert [s["name"] for s in client.get(panel).json()["sessions"]] == ["Mine"]


def test_codex_is_asked_to_quit_so_that_its_run_can_be_resumed(project: ProjectEntry, tmp_path: Path) -> None:
    agent = _agent(project, cli="codex")
    with TestClient(create_app()) as client:
        _post(client, agent, "run")
        _started(tmp_path, "codex")
        assert _post(client, agent, "stop")["resumable"]
        _post(client, agent, "resume")
        assert f"resume\n{CODEX_ID}\n" in _started(tmp_path, "codex", times=2)


def test_a_run_ends_when_its_program_exits(project: ProjectEntry, tmp_path: Path) -> None:
    (tmp_path / "opencode").write_text("#!/bin/sh\necho bye\n", encoding="utf-8")
    (tmp_path / "opencode").chmod(0o755)
    agent = _agent(project, cli="opencode")
    with TestClient(create_app()) as client:
        _post(client, agent, "run")
        ended = _wait(lambda: (run := _run_of(client, agent))["ended_at"] and run)
        assert not ended["running"] and ended["terminal_id"]
        # The next run replaces it
        assert _post(client, agent, "run")["terminal_id"] != ended["terminal_id"]


def test_a_run_needs_its_folder_and_its_cli(
    project: ProjectEntry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = project.sources["app"] / "gone"
    folder.mkdir()
    lost = _agent(project, name="Lost", folder=str(folder))
    folder.rmdir()
    agent = _agent(project)
    monkeypatch.setattr(terminal, "_resolve_preset_command", lambda preset: (None, []))
    with TestClient(create_app()) as client:
        assert client.post(f"{URL}/{lost}/run").json()["detail"] == f"Its folder no longer exists: {folder}"
        assert "'Claude Code' is not installed" in client.post(f"{URL}/{agent}/run").json()["detail"]
        assert client.post(f"{URL}/999/run").json()["detail"] == "This agent no longer exists"
        assert _run_of(client, agent) is None


def test_deleting_an_agent_removes_what_its_runs_left(project: ProjectEntry, tmp_path: Path) -> None:
    agent = _agent(project)
    with TestClient(create_app()) as client:
        _post(client, agent, "run")
        _started(tmp_path, "claude")
        _post(client, agent, "stop")
        [task] = (tmp_path / "home" / "agent-runs").iterdir()
        assert client.delete(f"{URL}/{agent}").json() == {"agents": []}
        assert terminal.get_session_record(task.stem) is None
        assert not agent_task_path(task.stem).exists() and not agent_guide_path(task.stem).exists()


def _report(run: str, status: str, summary: str) -> str:
    """Report as the agent does, over MCP. Returns the error, if any."""

    async def call() -> str:
        async with Client(build_server()) as agent:
            result = await agent.call_tool("report_agent_run", {"run": run, "status": status, "summary": summary})
            return result.content[0].text if result.is_error else ""

    return asyncio.run(call())


def _runs(client: TestClient, agent: int) -> list[tuple[str, str]]:
    return [(run["status"], run["summary"]) for run in client.get(f"{URL}/{agent}/runs").json()["runs"]]


def test_an_agent_reports_how_its_run_goes(project: ProjectEntry, tmp_path: Path) -> None:
    agent = _agent(project)
    with TestClient(create_app()) as client:
        assert _post(client, agent, "run")["status"] == "running"
        [task] = (tmp_path / "home" / "agent-runs").iterdir()
        run = task.stem
        for status in ("working", "needs_you"):
            assert _report(run, status, f" {status}:\n  a question ") == ""
            shown = _run_of(client, agent)
            assert (shown["status"], shown["summary"], shown["running"]) == (status, f"{status}: a question", True)
        assert "Choose one of: working, needs_you, done" in _report(run, "stopped", "")
        assert "No active run has the id" in _report("something-else", "done", "")
        _report(run, "working", "long " * 100)
        assert len(_run_of(client, agent)["summary"]) <= 200

        # It ended without finishing, whatever it said before
        assert _post(client, agent, "stop")["status"] == "stopped"
        assert "No active run has the id" in _report(run, "done", "Too late")
        # What it said before does not count once it goes on
        resumed = _post(client, agent, "resume")
        assert (resumed["status"], resumed["summary"]) == ("running", "")
        _report(run, "done", "Found nothing")
        assert _post(client, agent, "stop")["status"] == "done"


def test_run_starts_again_when_the_agent_has_finished(project: ProjectEntry, tmp_path: Path) -> None:
    agent = _agent(project)
    with TestClient(create_app()) as client:
        first = _post(client, agent, "run")
        _started(tmp_path, "claude")
        [task] = (tmp_path / "home" / "agent-runs").iterdir()
        _report(task.stem, "done", "All good")
        assert _run_of(client, agent)["running"]  # its session is still open
        second = _post(client, agent, "run")
        assert second["status"] == "running" and second["terminal_id"] != first["terminal_id"]
        assert _runs(client, agent) == [("running", ""), ("done", "All good")]
        assert client.get(f"/api/projects/demo/terminals/{first['terminal_id']}/files").status_code == 404
        assert client.get(f"{URL}/999/runs").json() == {"runs": []}
