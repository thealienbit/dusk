"""Tests for Dusk local runtime engine, CLI, read-only MCP observability, and UI routes."""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import sys
import threading
import time
import tracemalloc
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.cli import main as cli_main
from dusk.common.errors import DuskError
from dusk.mcp.server import DuskSession, build_server
from dusk.registry import Registry
from dusk.runtime import (
    active_runtime_worktrees,
    init_shared_envs,
    load_manifest,
    read_service_logs,
    runtime_down,
    runtime_externals,
    runtime_restart,
    runtime_status,
    runtime_stop,
    runtime_switch,
    runtime_up,
    service_log_path,
    shared_env_path,
    validate_manifest,
)
from dusk.runtime.envs import ensure_service_links
from dusk.runtime.processes import port_open
from dusk.runtime.services import stop_service
from dusk.runtime.state import service_pid_path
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
        with pytest.raises(DuskError, match="is a real file/dir"):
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

        mcp_manifest = asyncio.run(mcp_server.call_tool("runtime_manifest", {})).structured_content
        assert mcp_manifest["configured"] is True
        assert mcp_manifest["errors"] == []
        mcp_logs = asyncio.run(
            mcp_server.call_tool("runtime_logs", {"service": "api", "lines": 20, "search": "BOOT_V2"})
        ).structured_content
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

# Stops the service it runs as, like the Dusk UI when it is a Dusk service itself.
_STOPS_ITSELF = """import os, signal, time
from dusk.runtime import runtime_status, runtime_stop
from dusk.registry import Registry

signal.signal(signal.SIGTERM, lambda *_: print("TERM", flush=True))
entry = Registry().get("demo")
while not os.path.exists("go"):
    time.sleep(0.05)
print("state", runtime_status(entry)["services"][0]["state"], flush=True)
runtime_stop(entry, "w")
print("ready", os.getpid(), flush=True)
"""


class _Stack:
    """A Dusk project whose services run small scripts from a temporary repo."""

    def __init__(self, tmp_path: Path):
        self.repo = repo = tmp_path / "app-repo"
        _make_service_repo(repo)
        (repo / "graceful.py").write_text(_GRACEFUL, encoding="utf-8")
        (repo / "stops_itself.py").write_text(_STOPS_ITSELF, encoding="utf-8")
        (repo / "new_session.py").write_text(_NEW_SESSION, encoding="utf-8")
        reg = Registry()
        init_project(reg, name="demo", sources={"app": repo}, init_git=False, auto_detect_source=False)
        self.entry = reg.get("demo")
        self.pids: set[int] = set()
        self.outside_groups: list[int] = []

    def write_manifest(self, infra: dict[str, dict] | None = None, **services: dict) -> None:
        # Most tests are not about slow crashes, so workers are not watched unless a test asks for it.
        defaults = {"source": "app", "stop_timeout": 5, "start_grace": 0}
        full = {name: {**defaults, **svc} for name, svc in services.items()}
        manifest = {"version": 1, "infra": infra or {}, "services": full}
        (self.entry.vault_path / "_meta" / "runtime.yaml").write_text(json.dumps(manifest), encoding="utf-8")

    def server(self, port: int) -> dict:
        """A service that answers on `port`, with a pattern that also matches a hand-started copy."""
        return {
            "port": port,
            "command": f"exec {sys.executable} server.py {port} dusk",
            "process_pattern": f"server\\.py {port}",
            "start_timeout": 15,
        }

    def outside(self, *args: str, cwd: Path | None = None, **kwargs) -> int:
        """Start a process the way a user would, without Dusk."""
        proc = subprocess.Popen(
            list(args), cwd=cwd or self.repo, start_new_session=True, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, **kwargs,
        )  # fmt: skip
        threading.Thread(target=proc.wait, daemon=True).start()
        self.outside_groups.append(proc.pid)
        return proc.pid

    def outside_on(self, port: int) -> int:
        pid = self.outside(sys.executable, "server.py", str(port), "outside")
        _wait_port(port)
        return pid

    def up(self, commands: dict[str, str], stop_timeout: int = 10) -> None:
        self.write_manifest(
            **{name: {"command": command, "stop_timeout": stop_timeout} for name, command in commands.items()}
        )
        assert runtime_up(self.entry)["ok"]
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


def _wait_port(port: int) -> None:
    deadline = time.monotonic() + 15
    while not port_open(port):
        assert time.monotonic() < deadline, f"nothing opened port {port}"
        time.sleep(0.05)


def _served_by(port: int) -> str:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
        return response.read().decode().split(":")[0]


def _running(pid: int) -> bool:
    stat = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(stat) and not stat.startswith("Z")


@pytest.fixture
def stack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    made = _Stack(tmp_path)
    yield made
    for group in made.outside_groups:
        try:
            os.killpg(group, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass  # already gone; macOS reports a group of zombies as not permitted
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


def test_a_service_can_stop_itself(stack: _Stack):
    stack.up({"w": f"exec {sys.executable} stops_itself.py"})
    (stack.repo / "go").touch()

    # "ready" is printed only if the stop returned, so it did not wait for itself or kill itself.
    stack.wait_ready()

    assert "state up\n" in stack.log()
    assert stack.log().count("TERM\n") == 1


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
        with pytest.raises(DuskError, match=f"Still running after SIGKILL: pids {pid}"):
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
                with pytest.raises(DuskError, match=rf"running for 'demo': up \(pid {os.getpid()}, started"):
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
        with pytest.raises(DuskError, match=rf"up \(pid {other.pid}, started"):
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
    with pytest.raises(DuskError, match="Unknown service"):
        runtime_stop(stack.entry, "nope")

    runtime_stop(stack.entry, "w")


# ---------------------------------------------------------------------------
# Processes Dusk did not start
# ---------------------------------------------------------------------------


def _agree(stack: _Stack, **kwargs) -> dict:
    return {row["service"]: row["processes"] for row in runtime_externals(stack.entry, **kwargs)}


def test_a_process_dusk_did_not_start_is_external_even_if_it_matches(stack: _Stack):
    port = _find_free_port()
    stack.write_manifest(api=stack.server(port))
    pid = stack.outside_on(port)

    row = runtime_status(stack.entry)["services"][0]
    assert row["state"] == "external"
    assert [proc["pid"] for proc in row["external"]["processes"]] == [pid]
    assert f"pid {pid}: " in row["external"]["reason"] and "server.py" in row["external"]["reason"]
    assert active_runtime_worktrees(stack.entry) == {}

    assert runtime_up(stack.entry)["services"][0]["action"] == "skipped_external"
    with pytest.raises(DuskError, match=f"left as it is: port {port} is used by"):
        runtime_restart(stack.entry, "api")
    with pytest.raises(DuskError, match=f"left as it is: port {port} is used by"):
        runtime_switch(stack.entry, "api")
    with pytest.raises(DuskError, match=f"Left alone: port {port}"):
        runtime_stop(stack.entry, "api")
    assert runtime_down(stack.entry)["services"][0]["action"] == "left_external"
    assert _running(pid)


def test_an_approved_process_is_replaced(stack: _Stack):
    port = _find_free_port()
    stack.write_manifest(api=stack.server(port))
    outside = stack.outside_on(port)

    result = runtime_up(stack.entry, replace=_agree(stack))

    assert result["services"][0]["action"] == "started"
    assert not _running(outside)
    assert _served_by(port) == "dusk"
    assert active_runtime_worktrees(stack.entry) == {"app": str(stack.repo.resolve())}
    runtime_down(stack.entry)


def test_approval_does_not_cover_a_different_process(stack: _Stack):
    port = _find_free_port()
    stack.write_manifest(api=stack.server(port))
    pid = stack.outside_on(port)
    agreed = _agree(stack)["api"]

    other_pid = [{**agreed[0], "pid": pid + 1}]
    reused_pid = [{**agreed[0], "started": agreed[0]["started"] - 60}]
    for replace in (other_pid, reused_pid):
        assert runtime_up(stack.entry, replace={"api": replace})["services"][0]["action"] == "skipped_external"
        with pytest.raises(DuskError, match="left as it is"):
            runtime_restart(stack.entry, "api", replace={"api": replace})
    assert _running(pid)


def test_dusk_recognises_its_service_without_the_pid_file(stack: _Stack):
    port = _find_free_port()
    stack.write_manifest(api=stack.server(port))
    runtime_up(stack.entry)
    pid = stack.leader("api")
    stack.pids.add(pid)
    service_pid_path("demo", "api").unlink()

    row = runtime_status(stack.entry)["services"][0]
    assert (row["state"], row["pid"]) == ("up", pid)
    assert runtime_up(stack.entry)["services"][0]["action"] == "already_running"
    runtime_stop(stack.entry, "api")
    assert not _running(pid)


def test_dusk_recognises_a_child_of_its_crashed_service(stack: _Stack):
    port = _find_free_port()
    server = stack.server(port)
    stack.write_manifest(api={**server, "command": server["command"].removeprefix("exec ") + "; true"})
    runtime_up(stack.entry)
    stack.crash_leader("api")
    assert port_open(port)

    assert runtime_status(stack.entry)["services"][0]["state"] == "up"
    runtime_stop(stack.entry, "api")
    assert not port_open(port)


def test_worker_started_outside_dusk(stack: _Stack):
    command = f"exec {sys.executable} graceful.py 0 worker-{os.getpid()}"
    stack.write_manifest(w={"command": command, "process_pattern": f"worker-{os.getpid()}"})
    outside = stack.outside(sys.executable, "graceful.py", "0", f"worker-{os.getpid()}")

    assert runtime_status(stack.entry)["services"][0]["state"] == "external"
    with pytest.raises(DuskError, match="Dusk did not start it"):
        runtime_restart(stack.entry, "w")
    assert _running(outside)

    runtime_restart(stack.entry, "w", replace=_agree(stack, before_restart=True))
    assert not _running(outside)

    # A second copy started by hand must not cost the user the one Dusk runs.
    ours = stack.wait_ready()
    outside = stack.outside(sys.executable, "graceful.py", "0", f"worker-{os.getpid()}")
    with pytest.raises(DuskError, match="left as it is"):
        runtime_restart(stack.entry, "w")
    assert _running(ours) and _running(outside)
    runtime_down(stack.entry)


def test_a_shell_that_mentions_a_worker_is_not_the_worker(stack: _Stack):
    marker = f"worker-{os.getpid()}-mentioned"
    stack.write_manifest(w={"command": "exec sleep 300", "process_pattern": marker})
    # The trailing command keeps the shell itself alive, as in an agent's or a user's terminal.
    shell = stack.outside("/bin/sh", "-c", f"sleep 300; echo {marker}")

    assert runtime_status(stack.entry)["services"][0]["state"] == "DOWN"
    assert runtime_externals(stack.entry) == []
    runtime_up(stack.entry)
    runtime_down(stack.entry)
    assert _running(shell)


def test_container_ports_are_never_offered(stack: _Stack, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    port = _find_free_port()
    stack.write_manifest(api=stack.server(port))
    # Colima publishes every container port through one ssh process with a title like this.
    title = "ssh: /home/me/.colima/_lima/colima/ssh.sock [mux]"
    pid = stack.outside(title, "server.py", str(port), "x", executable=sys.executable)
    _wait_port(port)
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "docker").write_text("#!/bin/sh\necho auth-adminer\n", encoding="utf-8")
    (fake / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake}{os.pathsep}{os.environ['PATH']}")

    row = runtime_externals(stack.entry)[0]
    assert row["container"] == "auth-adminer" and not row["stoppable"]
    assert "docker stop auth-adminer" in row["reason"]
    with pytest.raises(DuskError, match="auth-adminer"):
        runtime_restart(stack.entry, "api", replace={"api": row["processes"]})
    assert _running(pid)


def test_another_dusk_service_on_the_port_is_named(stack: _Stack):
    port = _find_free_port()
    stack.write_manifest(first=stack.server(port), second=stack.server(port))
    runtime_up(stack.entry, services=["first"])
    stack.pids.add(stack.leader("first"))

    row = runtime_externals(stack.entry, ["second"])[0]
    assert "dusk run stop first -p demo" in row["reason"] and not row["stoppable"]
    runtime_down(stack.entry)


def test_cli_asks_before_replacing(stack: _Stack, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture):
    port = _find_free_port()
    stack.write_manifest(api=stack.server(port))
    pid = stack.outside_on(port)
    answers = iter(["", "y"])
    monkeypatch.setattr("builtins.input", lambda prompt: print(prompt) or next(answers))

    # Nobody to ask: say how to go on, fail, and touch nothing.
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    assert cli_main(["run", "up", "-p", "demo"]) == 1
    assert "--replace-external" in capsys.readouterr().err
    assert _running(pid)

    # Enter means no.
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    assert cli_main(["run", "up", "-p", "demo"]) == 0
    out = capsys.readouterr().out
    assert f"Port {port} is needed by api" in out and f"pid {pid}  " in out
    assert "Stop it and start api? [y/N]" in out and "skipped_external" in out
    assert _running(pid)

    assert cli_main(["run", "restart", "api", "-p", "demo"]) == 0
    assert not _running(pid)
    assert _served_by(port) == "dusk"
    runtime_down(stack.entry)

    pid = stack.outside_on(port)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    assert cli_main(["run", "up", "--replace-external", "-p", "demo"]) == 0
    assert not _running(pid)
    runtime_down(stack.entry)


def test_web_api_replaces_only_what_the_user_agreed_to(stack: _Stack):
    port = _find_free_port()
    stack.write_manifest(api=stack.server(port))
    pid = stack.outside_on(port)
    base = "/api/projects/demo/runtime"

    with TestClient(create_app(registry=Registry())) as client:
        rows = client.get(f"{base}/externals", params={"service": "api", "before_restart": True}).json()["externals"]
        assert [(row["service"], row["port"], row["stoppable"]) for row in rows] == [("api", port, True)]
        assert [proc["pid"] for proc in rows[0]["processes"]] == [pid]

        # Older pages send no body at all.
        refused = client.post(f"{base}/services/api/restart")
        assert refused.status_code == 400 and f"port {port}" in refused.json()["detail"]
        assert client.post(f"{base}/up", json={}).json()["services"][0]["action"] == "skipped_external"
        assert client.post(f"{base}/up", json={"replace": {"api": [{"pid": "x"}]}}).status_code == 422
        assert _running(pid)

        agreed = {"replace": {"api": rows[0]["processes"]}}
        assert client.post(f"{base}/services/api/restart", json=agreed).json()["start"]["action"] == "started"
    assert not _running(pid)
    assert _served_by(port) == "dusk"
    runtime_down(stack.entry)


# ---------------------------------------------------------------------------
# Crashes during startup
# ---------------------------------------------------------------------------

_CRASH = "echo noise; echo 'redis: connection refused'; exit 3"


def test_up_reports_a_worker_that_crashes(stack: _Stack):
    stack.write_manifest(w={"command": f"sleep 0.7; {_CRASH}", "start_grace": 10})

    started = time.monotonic()
    row = runtime_up(stack.entry)["services"][0]

    assert time.monotonic() - started < 6
    assert row["action"] == "failed"
    first, *quoted, log = row["reason"].splitlines()
    assert first.startswith("w exited with code 3 after ")
    assert [line.strip() for line in quoted] == ["noise", "redis: connection refused"]
    assert log.strip() == f"Log: {service_log_path('demo', 'w')}"


def test_an_optional_worker_that_crashes_does_not_stop_up(stack: _Stack, capsys: pytest.CaptureFixture):
    stack.write_manifest(
        bad={"command": _CRASH, "optional": True, "start_grace": 1},
        good={"command": "exec sleep 300", "start_grace": 1},
    )

    assert cli_main(["run", "up", "-p", "demo"]) == 0

    out = capsys.readouterr().out
    assert "bad: failed_optional" in out and "exited with code 3" in out and "redis: connection refused" in out
    assert "good: started" in out
    runtime_down(stack.entry)


@pytest.mark.parametrize("health", [False, True], ids=["port", "health-url"])
def test_a_crash_is_reported_without_waiting_for_the_timeout(stack: _Stack, health: bool):
    port = _find_free_port()
    service = {"command": _CRASH, "port": port, "start_timeout": 30}
    if health:
        service["health_url"] = f"http://127.0.0.1:{port}/"
    stack.write_manifest(api=service)

    started = time.monotonic()
    row = runtime_up(stack.entry)["services"][0]

    assert row["action"] == "failed" and row["reason"].startswith("api exited with code 3")
    assert time.monotonic() - started < 6


def test_a_command_may_leave_its_server_in_the_background(stack: _Stack):
    port = _find_free_port()
    command = f"(sleep 1; exec {sys.executable} server.py {port} dusk) &"
    stack.write_manifest(api={"command": command, "port": port, "start_timeout": 15})

    assert runtime_up(stack.entry)["services"][0]["action"] == "started"
    runtime_down(stack.entry)
    assert not port_open(port)


def test_workers_are_watched_together(stack: _Stack):
    stack.write_manifest(**{f"w{i}": {"command": "exec sleep 300", "start_grace": 2} for i in range(4)})

    started = time.monotonic()
    result = runtime_up(stack.entry)
    took = time.monotonic() - started

    assert [row["action"] for row in result["services"]] == ["started"] * 4
    assert 2 <= took < 6  # one after another would take at least 8
    runtime_down(stack.entry)


def test_the_error_quotes_only_this_run(stack: _Stack):
    stack.write_manifest(w={"command": "echo old failure; exit 1", "start_grace": 2})
    assert "old failure" in runtime_up(stack.entry)["services"][0]["reason"]

    stack.write_manifest(w={"command": "kill -9 $$", "start_grace": 2})
    with pytest.raises(DuskError) as error:
        runtime_restart(stack.entry, "w")

    assert "w was killed by SIGKILL" in str(error.value)
    assert "old failure" not in str(error.value)


# ---------------------------------------------------------------------------
# Order and dependencies
# ---------------------------------------------------------------------------

_SLEEP = {"command": "exec sleep 300"}


def _errors(stack: _Stack) -> list[str]:
    manifest = load_manifest(stack.entry.vault_path)
    assert manifest is not None
    return validate_manifest(stack.entry, manifest)


def test_a_service_must_be_listed_below_what_it_depends_on(stack: _Stack):
    infra = {"db": {"start": "true"}}
    stack.write_manifest(infra=infra, web={**_SLEEP, "depends_on": ["api", "db"]}, api=_SLEEP)
    assert _errors(stack) == [
        "services.web: depends on 'api', which is listed below it. Move 'api' above 'web'."
    ]
    assert cli_main(["run", "validate", "-p", "demo"]) == 1
    assert runtime_status(stack.entry)["errors"] == _errors(stack)
    with pytest.raises(DuskError, match="Move 'api' above 'web'"):
        runtime_up(stack.entry)

    stack.write_manifest(infra=infra, api=_SLEEP, web={**_SLEEP, "depends_on": ["api", "db"]})
    assert _errors(stack) == []


def test_circular_dependencies_are_shown_once_as_a_loop(stack: _Stack):
    stack.write_manifest(
        a={**_SLEEP, "depends_on": ["b"]},
        b={**_SLEEP, "depends_on": ["c"]},
        c={**_SLEEP, "depends_on": ["a"]},
        d={**_SLEEP, "depends_on": ["d"]},
    )
    assert _errors(stack) == [
        "services.a: circular dependency a → b → c → a",
        "services.d: circular dependency d → d",
    ]


def test_a_bad_manifest_blocks_starting_but_never_stopping(stack: _Stack):
    stack.write_manifest(api=_SLEEP, web=_SLEEP)
    runtime_up(stack.entry)
    pids = [stack.leader("api"), stack.leader("web")]
    stack.pids.update(pids)
    stack.write_manifest(web={**_SLEEP, "depends_on": ["api"]}, api=_SLEEP)

    with pytest.raises(DuskError, match="Invalid runtime manifest"):
        runtime_restart(stack.entry, "api")
    with pytest.raises(DuskError, match="Invalid runtime manifest"):
        runtime_switch(stack.entry, "api")
    assert all(_running(pid) for pid in pids)

    runtime_stop(stack.entry, "api")
    runtime_down(stack.entry)
    assert not any(_running(pid) for pid in pids)


def test_up_service_brings_what_it_depends_on(stack: _Stack):
    stack.write_manifest(
        infra={"db": {"start": "true"}, "redis": {"start": "true"}, "other-db": {"start": "true"}},
        api={**_SLEEP, "depends_on": ["db"]},
        unrelated={**_SLEEP, "depends_on": ["other-db"]},
        web={**_SLEEP, "depends_on": ["api"]},
    )

    result = runtime_up(stack.entry, services=["web"])
    assert [row["name"] for row in result["infra"]] == ["db"]
    assert [row["name"] for row in result["services"]] == ["api", "web"]
    runtime_down(stack.entry)

    result = runtime_up(stack.entry, services=["web"], with_deps=False)
    assert (result["infra"], [row["name"] for row in result["services"]]) == ([], ["web"])
    runtime_down(stack.entry)

    assert len(runtime_up(stack.entry)["infra"]) == 3
    runtime_down(stack.entry)
    with pytest.raises(DuskError, match="Unknown service 'nope'"):
        runtime_up(stack.entry, services=["nope"])
    assert cli_main(["run", "up", "--no-deps", "-p", "demo"]) == 1


def test_a_service_waits_for_the_worker_it_depends_on(stack: _Stack):
    stack.write_manifest(
        worker={"command": f"sleep 0.5; {_CRASH}", "start_grace": 5},
        web={**_SLEEP, "depends_on": ["worker"]},
    )

    worker, web = runtime_up(stack.entry)["services"]

    assert worker["action"] == "failed" and "worker exited with code 3" in worker["reason"]
    assert (web["action"], web["reason"]) == ("skipped", "needs worker, which failed")
    assert not service_pid_path("demo", "web").exists()


def test_a_group_switches_in_the_order_of_the_file(stack: _Stack):
    group = {**_SLEEP, "switch_group": "all"}
    stack.write_manifest(api=group, web={**group, "depends_on": ["api"]})

    result = runtime_switch(stack.entry, "web", include_group=True)

    assert [row["name"] for row in result["switched"]] == ["api", "web"]
    runtime_down(stack.entry)


# ---------------------------------------------------------------------------
# Failures during up and down
# ---------------------------------------------------------------------------


def _actions(rows: list[dict]) -> dict[str, str]:
    return {row["name"]: row["action"] for row in rows}


def test_up_skips_only_what_needs_a_failed_service(stack: _Stack, capsys: pytest.CaptureFixture):
    stack.write_manifest(
        api={"command": _CRASH, "port": _find_free_port()},
        web={**_SLEEP, "depends_on": ["api"]},
        e2e={**_SLEEP, "depends_on": ["web", "api"]},
        extra={**_SLEEP, "depends_on": ["api"], "optional": True},
        other=_SLEEP,
    )

    assert cli_main(["run", "up", "-p", "demo"]) == 1

    out = capsys.readouterr().out
    assert "[svc]   api: failed — exited with code 3" in out
    assert "[svc]   web: skipped — needs api, which failed\n" in out
    assert "[svc]   e2e: skipped — needs web, which was skipped; needs api, which failed\n" in out
    assert "[svc]   extra: skipped_optional — needs api, which failed\n" in out
    assert "[svc]   other: started (pid" in out
    runtime_down(stack.entry)


def test_up_skips_only_what_needs_failed_infra(stack: _Stack):
    stack.write_manifest(
        infra={
            "db": {"start": "echo no space left; exit 4"},
            "cache": {"start": "exit 1", "optional": True},
            "queue": {"start": "true", "port": _find_free_port(), "timeout": 1, "optional": True},
        },
        api={**_SLEEP, "depends_on": ["db"]},
        web={**_SLEEP, "depends_on": ["cache", "queue"]},
    )

    result = runtime_up(stack.entry)

    assert not result["ok"]
    assert _actions(result["infra"]) == {"db": "failed", "cache": "failed_optional", "queue": "failed_optional"}
    reason = result["infra"][0]["reason"]
    assert reason.startswith("db start command exited with code 4\n  no space left\n  Log: ")
    assert result["infra"][2]["reason"].startswith("queue did not open port")
    # An optional dependency does not hold a service back.
    assert _actions(result["services"]) == {"api": "skipped", "web": "started"}
    runtime_down(stack.entry)


def test_a_failed_optional_service_does_not_fail_up(stack: _Stack):
    stack.write_manifest(
        bad={"command": _CRASH, "port": _find_free_port(), "optional": True},
        web={**_SLEEP, "depends_on": ["bad"]},
    )

    result = runtime_up(stack.entry)

    assert result["ok"]
    assert _actions(result["services"]) == {"bad": "failed_optional", "web": "started"}
    runtime_down(stack.entry)


def test_what_already_runs_is_left_alone_when_its_dependency_fails(stack: _Stack):
    port = _find_free_port()
    outside = stack.outside_on(port)
    stack.write_manifest(web=_SLEEP)
    runtime_up(stack.entry)
    pid = stack.leader("web")
    stack.pids.add(pid)
    stack.write_manifest(
        api={"command": _CRASH, "port": _find_free_port()},
        web={**_SLEEP, "depends_on": ["api"]},
        by_hand={**_SLEEP, "port": port, "depends_on": ["api"]},
        needs_by_hand={**_SLEEP, "depends_on": ["by_hand"]},
    )
    agreed = {row["service"]: row["processes"] for row in runtime_externals(stack.entry, None)}
    assert list(agreed) == ["by_hand"]

    result = runtime_up(stack.entry, replace=agreed)

    # The copy started by hand still works, so it is not stopped and what needs it can start.
    assert _actions(result["services"]) == {
        "api": "failed",
        "web": "already_running",
        "by_hand": "skipped_external",
        "needs_by_hand": "started",
    }
    assert _running(pid) and _running(outside)
    runtime_down(stack.entry)


@pytest.mark.parametrize("optional", [False, True], ids=["required", "optional"])
def test_a_service_that_takes_too_long_is_stopped(stack: _Stack, optional: bool):
    port = _find_free_port()
    stack.write_manifest(
        api={
            "command": f"echo loading; sleep 300 & exec {sys.executable} graceful.py 0",
            "port": port,
            "start_timeout": 1,
            "optional": optional,
        }
    )

    result = runtime_up(stack.entry)

    row = result["services"][0]
    assert row["action"] == ("failed_optional" if optional else "failed")
    assert f"api did not open port :{port} within 1s, so Dusk stopped it. Raise start_timeout" in row["reason"]
    assert "loading" in row["reason"]
    assert result["status"]["services"][0]["state"] == "DOWN"
    assert stack.log("api").count("TERM\n") <= 1
    assert not service_pid_path("demo", "api").exists()


def test_restart_stops_a_service_that_takes_too_long(stack: _Stack):
    stack.write_manifest(api={**_SLEEP, "port": _find_free_port(), "start_timeout": 1})

    with pytest.raises(DuskError, match="so Dusk stopped it"):
        runtime_restart(stack.entry, "api")

    assert runtime_status(stack.entry)["services"][0]["state"] == "DOWN"


def test_a_stuck_infra_command_is_stopped(stack: _Stack, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("dusk.runtime.services._INFRA_START_LIMIT", 1)
    stack.write_manifest(infra={"db": {"start": "echo pulling; sleep 301 & echo $! > child; wait"}}, web=_SLEEP)

    result = runtime_up(stack.entry)

    assert _actions(result["infra"]) == {"db": "failed"}
    assert "db start command was stopped after" in result["infra"][0]["reason"]
    assert "pulling" in result["infra"][0]["reason"]
    assert not _running(int((stack.entry.vault_path / "child").read_text()))
    assert _actions(result["services"]) == {"web": "started"}
    runtime_down(stack.entry)


def test_down_fails_when_something_would_not_stop(stack: _Stack, capsys: pytest.CaptureFixture):
    stack.write_manifest(
        infra={
            "gone": {"start": "true", "stop": "exit 1", "port": _find_free_port()},
            "stuck": {"start": "true", "stop": "exit 5"},
        },
        w=_SLEEP,
    )

    assert cli_main(["run", "down", "-p", "demo"]) == 0
    assert cli_main(["run", "down", "--infra", "-p", "demo"]) == 1

    out = capsys.readouterr().out
    assert "[infra] gone: stopped" in out
    assert "[infra] stuck: stop_failed" in out and "stop command exited with code 5" in out


def test_a_failed_worker_fails_a_group_switch(stack: _Stack):
    stack.write_manifest(
        w={"command": _CRASH, "start_grace": 2, "switch_group": "all"},
        web={**_SLEEP, "switch_group": "all"},
    )

    with pytest.raises(DuskError, match="w exited with code 3"):
        runtime_switch(stack.entry, "web", include_group=True)
    runtime_down(stack.entry)


# ---------------------------------------------------------------------------
# Env files
# ---------------------------------------------------------------------------


def test_env_file_is_refused_with_the_link_to_use(stack: _Stack):
    stack.write_manifest(api=_SLEEP)
    runtime_up(stack.entry)
    pid = stack.leader("api")
    stack.pids.add(pid)
    stack.write_manifest(
        api={**_SLEEP, "env_file": "api.env"},
        web={**_SLEEP, "workdir": "frontend/ui", "env_file": "web.env.local"},
        linked={**_SLEEP, "env_file": "api.env", "links": {".env": "env:api.env"}},
    )

    link = "Link the file to where the app reads it, such as links: "
    assert _errors(stack) == [
        f'services.api: env_file is no longer supported. {link}{{.env: "env:api.env"}}',
        f'services.web: env_file is no longer supported. {link}{{frontend/ui/.env.local: "env:web.env.local"}}',
        "services.linked: env_file is no longer supported. Remove it; 'links' already provides the file.",
    ]
    with pytest.raises(DuskError, match="env_file is no longer supported"):
        runtime_up(stack.entry)
    runtime_down(stack.entry)
    assert not _running(pid)


def test_the_app_reads_the_shared_env_file_itself(stack: _Stack):
    shared = shared_env_path("demo", "api.env")
    shared.write_text("TOKEN='a # b' # note\n", encoding="utf-8")
    command = '. ./.env; echo "got [$TOKEN]"; exec sleep 300'
    stack.write_manifest(api={"command": command, "links": {".env": "env:api.env"}, "start_grace": 1})

    assert runtime_up(stack.entry)["ok"]

    assert "got [a # b]" in stack.log("api")
    assert (stack.repo / ".env").readlink() == shared
    runtime_down(stack.entry)


# ---------------------------------------------------------------------------
# Logs
# ---------------------------------------------------------------------------


def _peak_memory(action) -> int:
    tracemalloc.start()
    try:
        action()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize("ending", ["", "\n"], ids=["open-line", "complete"])
def test_the_last_lines_are_exact_across_blocks(
    stack: _Stack, monkeypatch: pytest.MonkeyPatch, ending: str
):
    monkeypatch.setattr("dusk.runtime.status._BLOCK", 7)  # cuts through lines and characters
    lines = [f"{i} " + "é→🙂" * (i % 4) for i in range(60)] + ["", "x" * 50, ""] + ["last"]
    service_log_path("demo", "w").write_text("\n".join(lines) + ending, encoding="utf-8")

    for count in (1, 2, 3, 10, len(lines), 500):
        assert read_service_logs(stack.entry, "w", lines=count)["lines"] == lines[-count:]
    service_log_path("demo", "w").write_text("", encoding="utf-8")
    assert read_service_logs(stack.entry, "w")["lines"] == []


def test_reading_a_huge_log_takes_little_memory(stack: _Stack):
    log = service_log_path("demo", "w")
    with log.open("wb") as fh:
        fh.truncate(2 * 1024**3)  # takes no disk space
        fh.seek(0, os.SEEK_END)
        fh.write(b"\n" + b"".join(b"line %d\n" % i for i in range(1000)))
    result: dict = {}

    peak = _peak_memory(lambda: result.update(read_service_logs(stack.entry, "w", lines=3)))

    assert result["lines"] == ["line 997", "line 998", "line 999"]
    assert peak < 2 * 1024**2


def test_search_keeps_only_the_last_matches(stack: _Stack):
    log = service_log_path("demo", "w")
    log.write_text("".join(f"{'ERROR' if i % 2 else 'info'} request {i}\n" for i in range(200_000)))
    result: dict = {}

    peak = _peak_memory(lambda: result.update(read_service_logs(stack.entry, "w", lines=2, search="error")))

    assert result["lines"] == ["ERROR request 199997", "ERROR request 199999"]
    assert peak < 1024**2 < log.stat().st_size


def test_a_large_log_is_set_aside_on_the_next_start(stack: _Stack, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("dusk.runtime.state._LOG_LIMIT", 1000)
    stack.write_manifest(infra={"db": {"start": "echo db up"}}, w={"command": "echo hello; exec sleep 300"})
    logs = {name: service_log_path("demo", name) for name in ("w", "infra")}
    for name, log in logs.items():
        log.write_text(f"small {name}\n", encoding="utf-8")

    runtime_up(stack.entry)
    assert all(log.read_text().startswith("small ") for log in logs.values())

    for text in ("first", "second"):
        for log in logs.values():
            log.write_text(f"{text}\n" + "x" * 1000, encoding="utf-8")
        runtime_up(stack.entry)  # `w` already runs, so its log is still in use
        assert logs["w"].read_text().startswith(text)
        runtime_restart(stack.entry, "w")
        for log in logs.values():
            assert log.with_name(f"{log.name}.1").read_text().startswith(text)
            assert text not in log.read_text() and "Starting" in log.read_text()
    assert sorted(path.name for path in logs["w"].parent.iterdir()) == [
        "infra.log", "infra.log.1", "w.log", "w.log.1",
    ]  # fmt: skip
    runtime_down(stack.entry)


# ---------------------------------------------------------------------------
# Services removed from the manifest while they run
# ---------------------------------------------------------------------------


def test_a_renamed_service_is_reported_and_stopped(stack: _Stack, capsys: pytest.CaptureFixture):
    command = {"command": f"exec {sys.executable} graceful.py 0.3"}
    stack.write_manifest(web=command, worker=command)
    runtime_up(stack.entry)
    pids = {name: stack.wait_ready(name) for name in ("web", "worker")}
    stack.write_manifest(frontend=_SLEEP)

    warnings = runtime_status(stack.entry)["warnings"]
    assert warnings[0] == (
        "web is still running, but it is no longer in _meta/runtime.yaml. "
        "Stop it with: dusk run stop web -p demo"
    )
    assert len(warnings) == 2 and warnings[1].startswith("worker is still running")

    assert cli_main(["run", "up", "-p", "demo"]) == 0
    assert "WARN: web is still running" in capsys.readouterr().err
    assert _running(pids["web"]) and _running(pids["worker"])

    assert cli_main(["run", "stop", "web", "-p", "demo"]) == 0
    assert not _running(pids["web"]) and _running(pids["worker"])

    assert _actions(runtime_down(stack.entry)["services"]) == {"worker": "stopped", "frontend": "stopped"}
    assert not _running(pids["worker"])
    for name in ("web", "worker"):
        assert stack.log(name).count("TERM\n") == 1 and "clean" in stack.log(name)
    assert runtime_status(stack.entry)["warnings"] == []


def test_a_stale_pid_file_is_not_a_lost_service(stack: _Stack):
    stack.write_manifest(web=_SLEEP)
    outside = stack.outside("sleep", "300")
    pid_file = service_pid_path("demo", "old")
    pid_file.write_text(f"{outside}\n", encoding="utf-8")
    long_ago = time.time() - 3600
    os.utime(pid_file, (long_ago, long_ago))  # recorded before this process started, so the PID was reused

    assert runtime_status(stack.entry)["warnings"] == []
    with pytest.raises(DuskError, match="Unknown service 'old'. Available: web"):
        runtime_stop(stack.entry, "old")
    runtime_down(stack.entry)
    assert _running(outside)


def test_a_lost_service_frees_its_port(stack: _Stack):
    port = _find_free_port()
    service = {"command": f"exec {sys.executable} server.py {port} dusk", "port": port}
    stack.write_manifest(web=service)
    runtime_up(stack.entry)
    stack.pids.add(stack.leader("web"))
    stack.write_manifest(frontend=service)

    row = runtime_up(stack.entry)["services"][0]
    assert row["action"] == "skipped_external" and "`dusk run stop web -p demo` frees it" in row["reason"]

    runtime_stop(stack.entry, "web")
    assert runtime_up(stack.entry)["services"][0]["action"] == "started"
    runtime_down(stack.entry)


# ---------------------------------------------------------------------------
# Editing files in the web UI
# ---------------------------------------------------------------------------


def test_the_web_api_saves_only_a_valid_manifest(stack: _Stack):
    path = stack.entry.vault_path / "_meta" / "runtime.yaml"
    good = "# keep this comment\nservices:\n  api: {source: app, command: exec sleep 300}\n"
    path.write_text(good, encoding="utf-8")
    path.chmod(0o640)
    url = "/api/projects/demo/runtime/manifest"

    with TestClient(create_app(registry=Registry())) as client:
        opened = client.get(url).json()
        assert (opened["name"], opened["path"], opened["content"]) == ("runtime.yaml", str(path), good)

        def save(content: str, base_hash: str = opened["hash"]) -> tuple[int, str]:
            res = client.put(url, json={"content": content, "base_hash": base_hash})
            return res.status_code, res.json().get("detail", "")

        web = "  web: {source: app, command: x, depends_on: [db]}\n  db: {source: nope, command: x}\n"
        status, detail = save("services:\n" + web)
        assert status == 400 and len(detail.splitlines()) == 2
        assert "Move 'db' above 'web'" in detail and "source 'nope' is not linked" in detail
        assert save("services:\n  api: {source: app\n  web: x: y\n")[1].startswith(
            "Failed to parse _meta/runtime.yaml: line 3: "
        )
        for broken in ("- a", "services: [api]", "infra: 5", "shared: {envs: [a]}", "\tservices: {}",
                       "services: {api: {source: app, command: x, depends_on: 5}}"):  # fmt: skip
            assert save(broken)[0] == 400, broken
        assert client.put(url, json={"content": good}).status_code == 422
        assert path.read_text(encoding="utf-8") == good

        res = client.put(url, json={"content": good + "  web: {source: app, command: x}\n", "base_hash": opened["hash"]})
        assert [row["name"] for row in res.json()["status"]["services"]] == ["api", "web"]
        assert path.read_text(encoding="utf-8").startswith("# keep this comment")
        assert path.stat().st_mode & 0o777 == 0o640

        # The file is no longer the one that was opened.
        status, detail = save(good)
        assert status == 409 and "changed on disk since you opened it" in detail
        assert "web:" in path.read_text(encoding="utf-8")


def test_the_web_api_does_not_overwrite_a_changed_env_file(stack: _Stack, tmp_path: Path):
    stack.write_manifest(api=_SLEEP)
    real = tmp_path / "kept-elsewhere.env"
    real.write_text("A=1\n", encoding="utf-8")
    shared = shared_env_path("demo", "api.env")
    shared.symlink_to(real)
    url = "/api/projects/demo/runtime/envs/api.env"

    with TestClient(create_app(registry=Registry())) as client:
        opened = client.get(url).json()
        assert client.put(url, json={"content": "A=2\n", "base_hash": opened["hash"]}).status_code == 200
        assert shared.is_symlink() and real.read_text(encoding="utf-8") == "A=2\n"
        assert client.put(url, json={"content": "A=3\n", "base_hash": opened["hash"]}).status_code == 409
        assert real.read_text(encoding="utf-8") == "A=2\n"

        # A file that does not exist yet can be created, once.
        new = "/api/projects/demo/runtime/envs/new.env"
        empty = client.get(new).json()
        assert client.put(new, json={"content": "B=1\n", "base_hash": empty["hash"]}).status_code == 200
        assert client.put(new, json={"content": "B=2\n", "base_hash": empty["hash"]}).status_code == 409


def test_the_move_suggestion_keeps_secrets_out_of_the_repo(stack: _Stack):
    stack.write_manifest(api={**_SLEEP, "links": {".env": "env:api.env"}})
    shared = shared_env_path("demo", "api.env")
    shared.write_text("A=shared\n", encoding="utf-8")
    dest = stack.repo / ".env"
    dest.write_text("A=mine\n", encoding="utf-8")

    def suggested() -> str:
        reason = runtime_up(stack.entry)["services"][0]["reason"]
        assert "is a real file/dir" in reason
        return reason.split("Move it aside first: ")[1]

    subprocess.run(["/bin/sh", "-c", suggested()], check=True)
    backups = shared.parent.parent / "env-backups"
    assert backups.stat().st_mode & 0o777 == 0o700
    assert [path.read_text(encoding="utf-8") for path in backups.iterdir()] == ["A=mine\n"]
    assert runtime_up(stack.entry)["ok"] and dest.is_symlink()
    runtime_down(stack.entry)

    # The shared file can be a link to the very file that is in the way.
    dest.unlink()
    shared.unlink()
    dest.write_text("A=only copy\n", encoding="utf-8")
    shared.symlink_to(dest)
    subprocess.run(["/bin/sh", "-c", suggested()], check=True)
    assert not shared.is_symlink() and shared.read_text(encoding="utf-8") == "A=only copy\n"
    assert runtime_up(stack.entry)["ok"] and dest.read_text(encoding="utf-8") == "A=only copy\n"
    runtime_down(stack.entry)
