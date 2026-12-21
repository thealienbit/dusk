"""Tests for Dusk local runtime engine, CLI, read-only MCP observability, and UI routes."""

from __future__ import annotations

import json
import subprocess
import sys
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
    runtime_status,
    runtime_switch,
    runtime_up,
    shared_env_path,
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
