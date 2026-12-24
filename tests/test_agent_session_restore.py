"""Agent panel tabs come back after Dusk restarts, with Antigravity and Codex conversation ids."""

from __future__ import annotations

import stat
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.constants import agent_guide_path
from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui import terminal as term_mod
from dusk.ui.app import create_app
from dusk.ui.terminal import TerminalManager, get_session_record


def _script(path: Path, body: str) -> Path:
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    argv_log = tmp_path / "argv.log"
    conversation = str(uuid.uuid4())
    codex_thread = str(uuid.uuid4())
    bins = tmp_path / "bin"
    bins.mkdir()
    fakes = {
        "claude": _script(bins / "claude", f'echo "claude $*" >> "{argv_log}"\nsleep 30\n'),
        # Antigravity: log the conversation id to the --log-file it is given.
        "agy": _script(
            bins / "agy",
            f'echo "agy $*" >> "{argv_log}"\n'
            'while [ $# -gt 0 ]; do [ "$1" = "--log-file" ] && LOG="$2"; shift; done\n'
            f'echo "I1222 manager.go] Full redraw for conversation {conversation} (epoch 1)" >> "$LOG"\n'
            "sleep 30\n",
        ),
        # Codex: like the real CLI, it reads keys in raw mode; the first Ctrl+C only shows a
        # hint, the second quits and prints how to resume.
        "codex": _script(
            bins / "codex",
            f'echo "codex $*" >> "{argv_log}"\n'
            "stty raw -echo\n"
            "n=0\n"
            f'echo "codex ready" >> "{argv_log}"\n'
            "while true; do\n"
            "  c=$(dd bs=1 count=1 2>/dev/null)\n"
            "  [ \"$c\" = \"$(printf '\\003')\" ] || continue\n"
            "  n=$((n+1))\n"
            f'  if [ $n -ge 2 ]; then printf "To continue this session, run:\\r\\n  codex resume {codex_thread}\\r\\n"; exit 0; fi\n'
            '  printf "Press Ctrl+C again to quit\\r\\n"\n'
            "done\n",
        ),
    }
    orig = term_mod._resolve_preset_command

    def fake_resolve(preset):
        if preset.id in fakes:
            return str(fakes[preset.id]), [str(fakes[preset.id])]
        return orig(preset)

    monkeypatch.setattr(term_mod, "_resolve_preset_command", fake_resolve)

    repo = tmp_path / "repo"
    repo.mkdir()
    reg = Registry()
    init_project(reg, name="demo", sources={"repo": repo}, init_git=False, auto_detect_source=False)
    return {
        "reg": reg,
        "argv": argv_log,
        "conversation": conversation,
        "codex_thread": codex_thread,
    }


def _argv(env) -> list[str]:
    path: Path = env["argv"]
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def _wait_for(check, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return False


def test_tabs_come_back_after_restart_with_conversation_ids(env):
    # First run: four tabs, one closed by the user.
    with TestClient(create_app(registry=env["reg"], terminal_manager=TerminalManager())) as client:
        made = {}
        for preset in ("claude", "agy", "shell", "codex"):
            res = client.post("/api/projects/demo/terminals", json={"preset": preset, "cwd": "repo"})
            assert res.status_code == 200, res.text
            made[preset] = res.json()["session"]
        closed = client.post("/api/projects/demo/terminals", json={"preset": "shell", "cwd": "repo"})
        client.delete(f"/api/projects/demo/terminals/{closed.json()['session']['id']}")

        # Wait until Antigravity has started and the fake Codex has set up its exit handler.
        assert _wait_for(lambda: any(line.startswith("agy") for line in _argv(env)))
        assert _wait_for(lambda: "codex ready" in _argv(env))
        listed = client.get("/api/projects/demo/terminals").json()["sessions"]
        assert [s["preset"] for s in listed] == ["claude", "agy", "shell", "codex"]
        assert all(not s["dormant"] for s in listed)
        # Antigravity's id is read from its log while it runs.
        agy = next(s for s in listed if s["preset"] == "agy")
        assert agy["cli_session_id"] == env["conversation"]
    # Stopping Dusk asked Codex to quit, which printed its id.
    assert get_session_record(made["codex"]["record_id"])["cli_session_id"] == env["codex_thread"]

    # Second run: the four open tabs are back, not running, in the same order.
    with TestClient(create_app(registry=env["reg"], terminal_manager=TerminalManager())) as client:
        listed = client.get("/api/projects/demo/terminals").json()["sessions"]
        assert [s["preset"] for s in listed] == ["claude", "agy", "shell", "codex"]
        assert all(s["dormant"] and not s["alive"] for s in listed)
        assert [s["record_id"] for s in listed] == [made[p]["record_id"] for p in ("claude", "agy", "shell", "codex")]

        # Opening each one resumes its own conversation.
        for dormant in listed:
            res = client.post(
                "/api/projects/demo/terminals", json={"resume_record_id": dormant["record_id"]}
            )
            assert res.status_code == 200, res.text
        expected = [
            f"--resume {made['claude']['cli_session_id']}",
            f"--conversation {env['conversation']}",
            f"codex resume {env['codex_thread']}",
        ]
        assert _wait_for(lambda: all(any(e in line for line in _argv(env)) for e in expected)), _argv(env)
        # Claude and Codex get the guide again when they resume.
        guide = agent_guide_path(made["claude"]["record_id"])
        assert any("--resume" in line and str(guide) in line for line in _argv(env))
        assert "- Project: demo" in agent_guide_path(made["codex"]["record_id"]).read_text(encoding="utf-8")
        assert not agent_guide_path(made["agy"]["record_id"]).exists()

        listed = client.get("/api/projects/demo/terminals").json()["sessions"]
        assert [s["preset"] for s in listed] == ["claude", "agy", "shell", "codex"]
        assert all(s["alive"] and not s["dormant"] for s in listed)
        # Shell tabs come back but are not offered as previous sessions.
        history = client.get("/api/projects/demo/terminals/history").json()["sessions"]
        assert sorted(r["preset"] for r in history) == ["agy", "claude", "codex"]


def test_closed_and_exited_tabs_do_not_come_back(env):
    with TestClient(create_app(registry=env["reg"], terminal_manager=TerminalManager())) as client:
        keep = client.post("/api/projects/demo/terminals", json={"preset": "claude", "cwd": "repo"})
        exits = client.post(
            "/api/projects/demo/terminals", json={"preset": "shell", "cwd": "repo"}
        ).json()["session"]
        with client.websocket_connect(f"/api/projects/demo/terminals/{exits['id']}/ws") as ws:
            ws.send_text("exit\r")
            assert _wait_for(lambda: not get_session_record(exits["record_id"])["open"])
    with TestClient(create_app(registry=env["reg"], terminal_manager=TerminalManager())) as client:
        listed = client.get("/api/projects/demo/terminals").json()["sessions"]
        assert [s["record_id"] for s in listed] == [keep.json()["session"]["record_id"]]
        # Closing a tab that has not been reopened just forgets it.
        res = client.delete(f"/api/projects/demo/terminals/{listed[0]['id']}")
        assert res.status_code == 200
        assert client.get("/api/projects/demo/terminals").json()["sessions"] == []
