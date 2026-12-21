"""Tests for Dusk interactive PTY terminal endpoints and vault live-reload watcher."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app
from dusk.ui.terminal import TerminalManager, detect_terminal_presets, vault_revision


def test_detect_terminal_presets_includes_shell_and_agents():
    presets = detect_terminal_presets()
    ids = [p["id"] for p in presets]
    assert ids == ["agy", "claude", "codex", "opencode", "cursor", "shell"]
    shell = next(p for p in presets if p["id"] == "shell")
    assert shell["available"] is True
    assert shell["binary"] is not None


def test_pty_websocket_roundtrip_resize_replay_and_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    source = tmp_path / "demo-repo"
    source.mkdir()
    init_project(
        reg,
        name="demo",
        sources={"demo-repo": source},
        init_git=False,
        auto_detect_source=False,
    )

    manager = TerminalManager()
    app = create_app(registry=reg, terminal_manager=manager)

    with TestClient(app) as client:
        presets_res = client.get("/api/terminals/presets")
        assert presets_res.status_code == 200
        assert any(p["id"] == "shell" and p["available"] for p in presets_res.json()["presets"])

        create_res = client.post(
            "/api/projects/demo/terminals",
            json={"preset": "shell", "cwd": "demo-repo", "cols": 90, "rows": 24},
        )
        assert create_res.status_code == 200, create_res.text
        session = create_res.json()["session"]
        sid = session["id"]
        assert session["alive"] is True
        assert session["cwd_label"] == "demo-repo"
        assert Path(session["cwd"]).resolve() == source.resolve()

        # Connect WebSocket, resize PTY, send command, and read echoed output
        with client.websocket_connect(f"/api/projects/demo/terminals/{sid}/ws") as ws:
            ws.send_text(json.dumps({"type": "resize", "cols": 110, "rows": 32}))
            ws.send_text("echo DUSK_PTY_MARKER_$DUSK_PROJECT\r")
            collected = b""
            deadline = time.monotonic() + 5.0
            while b"DUSK_PTY_MARKER_demo" not in collected and time.monotonic() < deadline:
                msg = ws.receive()
                if msg.get("bytes"):
                    collected += msg["bytes"]
                elif msg.get("text"):
                    collected += msg["text"].encode("utf-8")
            assert b"DUSK_PTY_MARKER_demo" in collected

        # Reconnect WebSocket and verify ring-buffer replay restores recent output
        with client.websocket_connect(f"/api/projects/demo/terminals/{sid}/ws") as ws:
            replayed = ws.receive_bytes()
            assert b"DUSK_PTY_MARKER_demo" in replayed

        # Delete session and verify cleanup
        del_res = client.delete(f"/api/projects/demo/terminals/{sid}")
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True

        list_res = client.get("/api/projects/demo/terminals")
        assert list_res.status_code == 200
        assert list_res.json()["sessions"] == []


def test_pty_rejects_external_origin_and_unknown_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    init_project(reg, name="demo", init_git=False, auto_detect_source=False)
    app = create_app(registry=reg)

    with TestClient(app) as client:
        bad_cwd = client.post(
            "/api/projects/demo/terminals",
            json={"preset": "shell", "cwd": "/tmp"},
        )
        assert bad_cwd.status_code == 400

        created = client.post(
            "/api/projects/demo/terminals",
            json={"preset": "shell", "cwd": "vault"},
        )
        assert created.status_code == 200
        sid = created.json()["session"]["id"]

        try:
            with client.websocket_connect(
                f"/api/projects/demo/terminals/{sid}/ws",
                headers={"origin": "https://evil.example.com"},
            ):
                raise AssertionError("External origin should have been rejected")
        except Exception:
            pass

        client.delete(f"/api/projects/demo/terminals/{sid}")


def test_vault_revision_detects_edits_and_new_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    init_project(reg, name="demo", init_git=False, auto_detect_source=False)
    vault_path = reg.get("demo").vault_path

    rev1 = vault_revision(vault_path)
    assert rev1

    new_doc = vault_path / "systems" / "live-reload-test.md"
    new_doc.write_text("# Live Reload\n", encoding="utf-8")
    rev2 = vault_revision(vault_path)
    assert rev2 != rev1

    new_doc.write_text("# Live Reload Updated\nWith more content.\n", encoding="utf-8")
    rev3 = vault_revision(vault_path)
    assert rev3 != rev2


def test_agent_session_naming_persistence_worktree_filter_and_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import stat

    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))

    # Create a lightweight fake `claude` CLI that logs its argv and waits
    fake_bin_dir = tmp_path / "fake-bin"
    fake_bin_dir.mkdir()
    argv_log = tmp_path / "claude-argv.log"
    fake_claude = fake_bin_dir / "claude"
    fake_claude.write_text(
        "#!/bin/sh\n"
        f'printf "%s\\n" "$*" >> "{argv_log}"\n'
        "sleep 30\n",
        encoding="utf-8",
    )
    fake_claude.chmod(fake_claude.stat().st_mode | stat.S_IXUSR)

    from dusk.ui import terminal as term_mod

    orig_resolve = term_mod._resolve_preset_command

    def fake_resolve(preset):
        if preset.id == "claude":
            return str(fake_claude), [str(fake_claude)]
        return orig_resolve(preset)

    monkeypatch.setattr(term_mod, "_resolve_preset_command", fake_resolve)

    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    repo_a.mkdir()
    repo_b.mkdir()

    reg = Registry()
    init_project(
        reg,
        name="demo",
        sources={"repo-a": repo_a, "repo-b": repo_b},
        init_git=False,
        auto_detect_source=False,
    )

    manager = TerminalManager()
    app = create_app(registry=reg, terminal_manager=manager)

    with TestClient(app) as client:
        # 1. Start a named Claude session in repo-a
        res = client.post(
            "/api/projects/demo/terminals",
            json={"preset": "claude", "cwd": "repo-a", "name": "Fix webhook"},
        )
        assert res.status_code == 200, res.text
        sess = res.json()["session"]
        assert sess["name"] == "Fix webhook"
        assert sess["cli_session_id"]
        assert sess["record_id"] == sess["cli_session_id"]
        cli_sid = sess["cli_session_id"]
        tab_id = sess["id"]

        # Wait briefly for fake claude to log its launch argv
        deadline = time.monotonic() + 3.0
        while not argv_log.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        lines = argv_log.read_text(encoding="utf-8").splitlines()
        assert any(f"--session-id {cli_sid}" in line and "--name Fix webhook" in line for line in lines)

        # 2. History filters by worktree/cwd and annotates active_terminal_id
        hist_a = client.get("/api/projects/demo/terminals/history", params={"cwd": str(repo_a)}).json()
        assert len(hist_a["sessions"]) == 1
        assert hist_a["sessions"][0]["name"] == "Fix webhook"
        assert hist_a["sessions"][0]["cli_session_id"] == cli_sid
        assert hist_a["sessions"][0]["active_terminal_id"] == tab_id

        hist_b = client.get("/api/projects/demo/terminals/history", params={"cwd": str(repo_b)}).json()
        assert hist_b["sessions"] == []

        # 3. Rename the live tab -> updates both live tab and persisted history
        ren = client.patch(
            f"/api/projects/demo/terminals/{tab_id}",
            json={"name": "Webhook retry fix"},
        )
        assert ren.status_code == 200
        assert ren.json()["session"]["name"] == "Webhook retry fix"
        hist_after_rename = client.get(
            "/api/projects/demo/terminals/history", params={"cwd": str(repo_a)}
        ).json()
        assert hist_after_rename["sessions"][0]["name"] == "Webhook retry fix"

        # 4. Resuming while already open returns the existing live tab (no duplicate spawn)
        reuse_res = client.post(
            "/api/projects/demo/terminals",
            json={"resume_record_id": sess["record_id"]},
        )
        assert reuse_res.status_code == 200
        assert reuse_res.json()["session"]["id"] == tab_id

        # 5. Close live tab, then resume via resume_record_id -> launches `claude --resume <cli_sid>`
        client.delete(f"/api/projects/demo/terminals/{tab_id}")
        resumed = client.post(
            "/api/projects/demo/terminals",
            json={"resume_record_id": sess["record_id"]},
        )
        assert resumed.status_code == 200, resumed.text
        resumed_sess = resumed.json()["session"]
        assert resumed_sess["id"] != tab_id
        assert resumed_sess["name"] == "Webhook retry fix"
        assert resumed_sess["cli_session_id"] == cli_sid

        deadline = time.monotonic() + 3.0
        while len(argv_log.read_text(encoding="utf-8").splitlines()) < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        lines2 = argv_log.read_text(encoding="utf-8").splitlines()
        assert any(f"--resume {cli_sid}" in line for line in lines2)

        client.delete(f"/api/projects/demo/terminals/{resumed_sess['id']}")

        # 6. Delete saved session from history
        del_hist = client.delete(f"/api/projects/demo/terminals/history/{sess['record_id']}")
        assert del_hist.status_code == 200
        assert del_hist.json()["deleted"] is True
        assert client.get("/api/projects/demo/terminals/history").json()["sessions"] == []

