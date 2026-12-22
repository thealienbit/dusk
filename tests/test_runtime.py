"""Tests for Dusk local runtime engine, CLI, read-only MCP observability, and UI routes."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.cli import main as cli_main
from dusk.core.runtime import (
    ensure_service_links,
    init_shared_envs,
    load_manifest,
    read_service_logs,
    runtime_down,
    runtime_restart,
    runtime_status,
    runtime_stop,
    runtime_switch,
    runtime_up,
    service_log_path,
    service_pid_path,
    shared_env_path,
    stop_service,
)
from dusk.core.vault import VaultError
from dusk.mcp.server import DuskSession, build_server
from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app


def _make_service_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "dev@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Dev"], check=True)
    (repo / ".env.example").write_text("GREETING=hello_default\n", encoding="utf-8")
    (repo / "server.py").write_text(
        """import os, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer

port = int(sys.argv[1])
label = sys.argv[2]
env_file = os.path.join(os.path.dirname(__file__), ".env")
greeting = "missing"
if os.path.isfile(env_file):
    for line in open(env_file):
        if line.startswith("GREETING="):
            greeting = line.split("=", 1)[1].strip()
print(f"BOOT {label} greeting={greeting}", flush=True)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(f"{label}:{greeting}".encode())
    def log_message(self, *args):
        pass

HTTPServer(("127.0.0.1", port), Handler).serve_forever()
""",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "init service"], check=True)


def _find_free_port() -> int:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_runtime_shared_env_symlinks_worktree_switch_logs_and_mcp_readonly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    repo = tmp_path / "app-repo"
    _make_service_repo(repo)

    # Create a second git worktree on branch feat/v2
    wt_v2 = tmp_path / "app-repo-v2"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-q", "-b", "feat/v2", str(wt_v2)],
        check=True,
    )
    # Modify server.py in v2 worktree so we can verify switching runs v2's code
    (wt_v2 / "server.py").write_text(
        (wt_v2 / "server.py").read_text(encoding="utf-8").replace("BOOT ", "BOOT_V2 "),
        encoding="utf-8",
    )

    init_project(reg, name="demo", sources={"app": repo}, init_git=False, auto_detect_source=False)
    entry = reg.get("demo")
    port = _find_free_port()

    # Write _meta/runtime.yaml
    manifest_file = entry.vault_path / "_meta" / "runtime.yaml"
    manifest_file.write_text(
        f"""version: 1
shared:
  envs:
    app.env:
      source: app
      template: ".env.example"
      description: "Shared app environment"
services:
  api:
    source: app
    port: {port}
    health_url: "http://127.0.0.1:{port}/health"
    command: "{sys.executable} server.py {port} api"
    process_pattern: 'server\.py {port}'
    links:
      ".env": "env:app.env"
    start_timeout: 15
    stop_timeout: 5
""",
        encoding="utf-8",
    )

    try:
        # 1. Init shared env from .env.example and customize secret
        init_res = init_shared_envs(entry)
        assert init_res[0]["status"] == "created"
        env_path = shared_env_path(entry.slug, "app.env")
        env_path.write_text("GREETING=shared_secret_42\n", encoding="utf-8")

        # 2. Bring up runtime on default (main) worktree
        up_res = runtime_up(entry)
        assert up_res["services"][0]["action"] == "started"
        assert (repo / ".env").is_symlink()
        assert (repo / ".env").resolve() == env_path.resolve()

        st = runtime_status(entry)
        assert st["configured"] is True
        assert st["services"][0]["state"] == "up"
        assert st["services"][0]["branch"] == "main"

        logs_main = read_service_logs(entry, "api", lines=50)
        assert "BOOT api greeting=shared_secret_42" in logs_main["text"]

        # 3. Verify safe symlink refusal when a worktree has a real .env file
        (wt_v2 / ".env").write_text("REAL_FILE=1\n", encoding="utf-8")
        manifest = load_manifest(entry.vault_path)
        assert manifest is not None
        with pytest.raises(VaultError, match="is a real file/dir"):
            ensure_service_links(entry.slug, manifest.services["api"], wt_v2)
        (wt_v2 / ".env").unlink()

        # 4. Switch service to feat/v2 worktree — symlinks shared .env automatically & runs v2 code
        sw_res = runtime_switch(entry, "api", "feat/v2")
        assert Path(sw_res["worktree"]).resolve() == wt_v2.resolve()
        assert (wt_v2 / ".env").is_symlink()
        assert (wt_v2 / ".env").resolve() == env_path.resolve()

        st_v2 = runtime_status(entry)
        assert st_v2["services"][0]["state"] == "up"
        assert st_v2["services"][0]["branch"] == "feat/v2"

        logs_v2 = read_service_logs(entry, "api", lines=50, search="BOOT_V2")
        assert "BOOT_V2 api greeting=shared_secret_42" in logs_v2["text"]

        # 5. Verify MCP exposes ONLY read-only observability (no up/down/switch/restart/stop tools)
        session = DuskSession(registry=reg, initial_project="demo")
        mcp_server = build_server(session)
        tool_names = set(mcp_server._tool_manager._tools.keys())
        assert {"runtime_manifest", "runtime_status", "runtime_logs"}.issubset(tool_names)
        assert not (tool_names & {"runtime_up", "runtime_down", "runtime_switch", "runtime_restart", "runtime_stop"})

        mcp_manifest = session.runtime_manifest()
        assert mcp_manifest["configured"] is True
        assert mcp_manifest["errors"] == []
        mcp_logs = session.runtime_logs("api", lines=20, search="BOOT_V2")
        assert "BOOT_V2 api greeting=shared_secret_42" in mcp_logs["text"]

        # 6. Verify CLI `dusk run status --format json` and UI endpoints
        assert cli_main(["run", "validate", "-p", "demo"]) == 0
        app = create_app(registry=reg)
        with TestClient(app) as client:
            ui_st = client.get("/api/projects/demo/runtime/status")
            assert ui_st.status_code == 200
            assert ui_st.json()["services"][0]["branch"] == "feat/v2"

            ui_logs = client.get("/api/projects/demo/runtime/logs/api", params={"search": "BOOT_V2"})
            assert ui_logs.status_code == 200
            assert "BOOT_V2" in ui_logs.json()["text"]

            ui_down = client.post("/api/projects/demo/runtime/down", json={"include_infra": False})
            assert ui_down.status_code == 200
            assert ui_down.json()["status"]["services"][0]["state"] == "DOWN"
    finally:
        runtime_down(entry, include_infra=False)


# ---------------------------------------------------------------------------
# Stopping services
# ---------------------------------------------------------------------------

# Prints its PID, then one line per SIGTERM, and "clean" after a shutdown lasting argv[1] seconds.
_GRACEFUL = """import asyncio, os, signal, sys

async def main():
    stop = asyncio.Event()

    def on_term():
        print("TERM", flush=True)
        stop.set()

    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, on_term)
    print("ready", os.getpid(), flush=True)
    await stop.wait()
    await asyncio.sleep(float(sys.argv[1]))
    print("clean", flush=True)

asyncio.run(main())
"""

# Starts graceful.py in its own session, so it is a descendant outside the process group.
_NEW_SESSION = """import subprocess, sys

subprocess.Popen([sys.executable, "graceful.py", "0"], start_new_session=True).wait()
"""


class _Stack:
    """A Dusk project whose services run small scripts from a temporary repo."""

    def __init__(self, tmp_path: Path):
        repo = tmp_path / "app-repo"
        _make_service_repo(repo)
        (repo / "graceful.py").write_text(_GRACEFUL, encoding="utf-8")
        (repo / "new_session.py").write_text(_NEW_SESSION, encoding="utf-8")
        reg = Registry()
        init_project(reg, name="demo", sources={"app": repo}, init_git=False, auto_detect_source=False)
        self.entry = reg.get("demo")
        self.pids: set[int] = set()

    def up(self, commands: dict[str, str], stop_timeout: int = 10) -> None:
        services = {
            name: {"source": "app", "command": command, "stop_timeout": stop_timeout}
            for name, command in commands.items()
        }
        manifest = {"version": 1, "services": services}
        (self.entry.vault_path / "_meta" / "runtime.yaml").write_text(json.dumps(manifest), encoding="utf-8")
        runtime_up(self.entry)
        self.pids.update(self.leader(name) for name in commands)

    def hold_up(self) -> None:
        """Write a manifest whose `up` blocks in its infra step until `release` (10s at most)."""
        self.up({"w": "exec sleep 300"})
        runtime_down(self.entry)
        path = self.entry.vault_path / "_meta" / "runtime.yaml"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        wait = "touch started; i=0; while [ ! -e go ] && [ $i -lt 100 ]; do sleep 0.1; i=$((i+1)); done"
        manifest["infra"] = {"gate": {"start": wait}}
        path.write_text(json.dumps(manifest), encoding="utf-8")

    def wait_held(self) -> None:
        deadline = time.monotonic() + 20
        while not (self.entry.vault_path / "started").exists():
            assert time.monotonic() < deadline, "up never reached its infra step"
            time.sleep(0.05)

    def release(self) -> None:
        (self.entry.vault_path / "go").touch()

    def leader(self, name: str = "w") -> int:
        return int(service_pid_path("demo", name).read_text(encoding="utf-8"))

    def log(self, name: str = "w") -> str:
        return service_log_path("demo", name).read_text(encoding="utf-8")

    def wait_ready(self, name: str = "w", runs: int = 1) -> int:
        """Wait until the script has started `runs` times and return its latest PID."""
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            ready = [line.split()[1] for line in self.log(name).splitlines() if line.startswith("ready ")]
            if len(ready) >= runs:
                self.pids.add(int(ready[-1]))
                return int(ready[-1])
            time.sleep(0.05)
        raise AssertionError(f"{name} never became ready: {self.log(name)}")

    def crash_leader(self, name: str = "w") -> None:
        pid = self.leader(name)
        os.kill(pid, signal.SIGKILL)
        _reap(pid)


def _reap(pid: int) -> None:
    """Collect an exited child, as the system does once the `dusk run` that started it has ended."""
    try:
        os.waitpid(pid, 0)
    except ChildProcessError:
        pass


def _running(pid: int) -> bool:
    stat = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(stat) and not stat.startswith("Z")


@pytest.fixture
def stack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    made = _Stack(tmp_path)
    yield made
    for pid in made.pids:
        if _running(pid):
            os.kill(pid, signal.SIGKILL)


def test_stop_sends_exactly_one_sigterm(stack: _Stack):
    # Two signals close together can merge into one, so a single stop proves little.
    names = [f"w{i}" for i in range(20)]
    stack.up({name: f"exec {sys.executable} graceful.py 0.3" for name in names})
    for name in names:
        stack.wait_ready(name)

    manifest = load_manifest(stack.entry.vault_path)
    assert manifest is not None
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda name: stop_service(stack.entry, manifest, name), names))

    assert [stack.log(name).count("TERM\n") for name in names] == [1] * len(names)
    assert all("clean" in stack.log(name) for name in names)


def test_stop_waits_for_the_service_behind_a_shell(stack: _Stack):
    stack.up({"w": f"{sys.executable} graceful.py 1.5; true"})
    pid = stack.wait_ready()
    threading.Thread(target=_reap, args=(stack.leader(),), daemon=True).start()

    runtime_stop(stack.entry, "w")

    assert "clean" in stack.log()
    assert not _running(pid)


def test_stop_does_not_wait_for_an_exited_child_of_dusk(stack: _Stack):
    # This test process started the service and never reaps it, as the web UI does.
    stack.up({"w": "exec sleep 300"})

    started = time.monotonic()
    runtime_stop(stack.entry, "w")

    assert time.monotonic() - started < 5


def test_stop_kills_a_service_that_ignores_sigterm(stack: _Stack):
    stack.up({"w": "trap '' TERM; echo ready $$; while :; do sleep 1; done"}, stop_timeout=1)
    pid = stack.wait_ready()

    runtime_stop(stack.entry, "w")

    assert not _running(pid)
    assert not service_pid_path("demo", "w").exists()


@pytest.mark.parametrize(
    "command",
    [f"{sys.executable} graceful.py 0.5 & sleep 300", f"exec {sys.executable} new_session.py"],
    ids=["backgrounded", "own-session"],
)
def test_stop_reaches_children(stack: _Stack, command: str):
    stack.up({"w": command})
    pid = stack.wait_ready()

    runtime_stop(stack.entry, "w")

    assert stack.log().count("TERM\n") == 1
    assert not _running(pid)


def test_stop_finds_children_of_a_crashed_service(stack: _Stack):
    stack.up({"w": f"{sys.executable} graceful.py 0; true"})
    pid = stack.wait_ready()
    stack.crash_leader()
    assert _running(pid)

    runtime_stop(stack.entry, "w")

    assert not _running(pid)


def test_up_replaces_children_of_a_crashed_service(stack: _Stack):
    command = f"{sys.executable} graceful.py 0; true"
    stack.up({"w": command})
    old = stack.wait_ready()
    stack.crash_leader()

    stack.up({"w": command})
    new = stack.wait_ready(runs=2)

    assert not _running(old)
    assert _running(new)
    runtime_down(stack.entry)
    assert not _running(new)


def test_stop_leaves_a_reused_pid_alone(stack: _Stack):
    stack.up({"w": "exec sleep 300"})
    runtime_stop(stack.entry, "w")
    stranger = subprocess.Popen(["sleep", "300"], start_new_session=True)
    stack.pids.add(stranger.pid)
    pid_file = service_pid_path("demo", "w")
    pid_file.write_text(f"{stranger.pid}\n", encoding="utf-8")
    an_hour_ago = time.time() - 3600
    os.utime(pid_file, (an_hour_ago, an_hour_ago))

    runtime_stop(stack.entry, "w")

    assert _running(stranger.pid)
    assert not pid_file.exists()


def test_failed_stop_is_reported_and_can_be_retried(stack: _Stack, monkeypatch: pytest.MonkeyPatch):
    stack.up({"w": "exec sleep 300"}, stop_timeout=1)
    pid = stack.leader()

    with monkeypatch.context() as patched:
        patched.setattr(os, "kill", lambda *_: None)
        patched.setattr(os, "killpg", lambda *_: None)
        with pytest.raises(VaultError, match=f"Still running after SIGKILL: pids {pid}"):
            runtime_stop(stack.entry, "w")
    assert stack.leader() == pid

    runtime_stop(stack.entry, "w")
    assert not _running(pid)


# ---------------------------------------------------------------------------
# One command at a time
# ---------------------------------------------------------------------------


def test_second_command_is_refused_while_one_runs(stack: _Stack):
    stack.hold_up()
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(runtime_up, stack.entry)
        try:
            stack.wait_held()
            for command in (
                lambda: runtime_down(stack.entry),
                lambda: runtime_stop(stack.entry, "w"),
                lambda: runtime_restart(stack.entry, "w"),
                lambda: runtime_switch(stack.entry, "w"),
                lambda: runtime_up(stack.entry),
            ):
                with pytest.raises(VaultError, match=rf"running for 'demo': up \(pid {os.getpid()}, started"):
                    command()
            assert runtime_status(stack.entry)["services"][0]["state"] == "DOWN"
            assert read_service_logs(stack.entry, "infra")["exists"]
        finally:
            stack.release()
        assert first.result()["services"][0]["action"] == "started"
    stack.pids.add(stack.leader())

    runtime_down(stack.entry)


def test_lock_covers_other_processes_and_ends_with_them(stack: _Stack):
    stack.hold_up()
    other = subprocess.Popen(
        [sys.executable, "-m", "dusk.cli", "run", "up", "-p", "demo"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        stack.wait_held()
        with pytest.raises(VaultError, match=rf"up \(pid {other.pid}, started"):
            runtime_down(stack.entry)
    finally:
        other.kill()
        other.wait()
        stack.release()

    assert runtime_up(stack.entry)["services"][0]["action"] == "started"
    stack.pids.add(stack.leader())
    runtime_down(stack.entry)


def test_lock_is_released_after_a_failed_command(stack: _Stack):
    stack.up({"w": "exec sleep 300"})
    with pytest.raises(VaultError, match="Unknown service"):
        runtime_stop(stack.entry, "nope")

    runtime_stop(stack.entry, "w")
