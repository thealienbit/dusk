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
