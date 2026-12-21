"""Tests for Dusk user settings persistence and embedded Neovim PTY editor."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.core.settings import (
    DEFAULT_SETTINGS,
    build_neovim_launch,
    load_settings,
    save_settings,
)
from dusk.core.vault import VaultError
from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app
from dusk.ui.terminal import TerminalManager


def test_settings_defaults_persistence_and_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    app = create_app(registry=reg)

    with TestClient(app) as client:
        res = client.get("/api/settings")
        assert res.status_code == 200
        data = res.json()
        assert data["settings"]["editor"]["code_editor"] == "codemirror"
        assert data["settings"]["editor"]["neovim_enabled"] is False
        assert data["settings"]["editor"]["neovim_config_mode"] == "default"
        assert data["settings"]["editor"]["terminal_font_size"] == 13
        assert data["settings"]["defaults"]["agent_preset"] == "agy"
        assert "neovim" in data and "available" in data["neovim"]

        # Update settings and verify persistence & font size clamping
        custom_dir = tmp_path / "my-nvim"
        custom_dir.mkdir()
        (custom_dir / "init.lua").write_text("-- custom init\n", encoding="utf-8")

        put_res = client.put(
            "/api/settings",
            json={
                "editor": {
                    "code_editor": "neovim",
                    "neovim_config_mode": "custom_init",
                    "neovim_config_path": str(custom_dir),
                    "terminal_font_family": '"JetBrainsMono Nerd Font", monospace',
                    "terminal_font_size": 99,
                },
                "defaults": {"agent_preset": "claude"},
            },
        )
        assert put_res.status_code == 200, put_res.text
        updated = put_res.json()["settings"]
        assert updated["editor"]["code_editor"] == "neovim"
        assert updated["editor"]["neovim_enabled"] is True
        assert updated["editor"]["neovim_config_mode"] == "custom_init"
        assert Path(updated["editor"]["neovim_config_path"]) == custom_dir.resolve()
        assert updated["editor"]["terminal_font_size"] == 22
        assert updated["defaults"]["agent_preset"] == "claude"

        # Reload directly from disk
        reloaded = load_settings()
        assert reloaded["editor"]["neovim_enabled"] is True
        assert reloaded["defaults"]["agent_preset"] == "claude"

        # Invalid custom_init path is rejected with 400
        bad_res = client.put(
            "/api/settings",
            json={
                "editor": {
                    "neovim_config_mode": "custom_init",
                    "neovim_config_path": str(tmp_path / "does-not-exist"),
                }
            },
        )
        assert bad_res.status_code == 400


def test_build_neovim_launch_modes(tmp_path: Path):
    if not shutil.which("nvim"):
        pytest.skip("nvim binary not installed on PATH")

    sock = tmp_path / "test.sock"
    target = tmp_path / "hello.py"

    # default (with explicit file_path -> no restore-session -c)
    s_default = {**DEFAULT_SETTINGS, "editor": {**DEFAULT_SETTINGS["editor"], "neovim_config_mode": "default"}}
    cmd, env = build_neovim_launch(s_default, socket_path=sock, file_path=target)
    assert "--listen" in cmd and str(sock) in cmd and str(target) in cmd
    assert "--clean" not in cmd
    assert "-c" not in cmd
    assert env == {}

    # default (no file_path, restore_session=True -> includes persistence.load() hook)
    cmd_restore, _ = build_neovim_launch(s_default, socket_path=sock, file_path=None)
    assert "-c" in cmd_restore
    assert any("persistence" in arg and "Session.vim" in arg for arg in cmd_restore)

    # default with restore_session=False -> omits -c
    s_no_restore = {
        **DEFAULT_SETTINGS,
        "editor": {**DEFAULT_SETTINGS["editor"], "neovim_config_mode": "default", "neovim_restore_session": False},
    }
    cmd_no_restore, _ = build_neovim_launch(s_no_restore, socket_path=sock, file_path=None)
    assert "-c" not in cmd_no_restore

    # clean (never injects restore-session hook)
    s_clean = {**DEFAULT_SETTINGS, "editor": {**DEFAULT_SETTINGS["editor"], "neovim_config_mode": "clean"}}
    cmd, env = build_neovim_launch(s_clean, socket_path=sock, file_path=None)
    assert "--clean" in cmd
    assert "-c" not in cmd
    assert env == {}

    # appname
    s_app = {
        **DEFAULT_SETTINGS,
        "editor": {
            **DEFAULT_SETTINGS["editor"],
            "neovim_config_mode": "appname",
            "neovim_appname": "nvim-dusk",
        },
    }
    cmd, env = build_neovim_launch(s_app, socket_path=sock, file_path=None)
    assert env == {"NVIM_APPNAME": "nvim-dusk"}
    assert "--clean" not in cmd

    # custom_init directory with init.lua
    cfg_dir = tmp_path / "custom-cfg"
    cfg_dir.mkdir()
    init_lua = cfg_dir / "init.lua"
    init_lua.write_text("-- test\n", encoding="utf-8")
    s_custom = {
        **DEFAULT_SETTINGS,
        "editor": {
            **DEFAULT_SETTINGS["editor"],
            "neovim_config_mode": "custom_init",
            "neovim_config_path": str(cfg_dir),
        },
    }
    cmd, _ = build_neovim_launch(s_custom, socket_path=sock, file_path=target)
    assert "-u" in cmd and str(init_lua.resolve()) in cmd

    # custom_init directory without init.lua or init.vim raises VaultError
    empty_dir = tmp_path / "empty-cfg"
    empty_dir.mkdir()
    s_empty = {
        **DEFAULT_SETTINGS,
        "editor": {
            **DEFAULT_SETTINGS["editor"],
            "neovim_config_mode": "custom_init",
            "neovim_config_path": str(empty_dir),
        },
    }
    with pytest.raises(VaultError):
        build_neovim_launch(s_empty, socket_path=sock, file_path=target)


def test_embedded_neovim_api_disabled_and_enabled_lifecycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    (repo / "one.py").write_text("print('one')\n", encoding="utf-8")
    (repo / "two.py").write_text("print('two')\n", encoding="utf-8")

    init_project(
        reg,
        name="demo",
        sources={"demo-repo": repo},
        init_git=False,
        auto_detect_source=False,
    )

    manager = TerminalManager()
    app = create_app(registry=reg, terminal_manager=manager)

    with TestClient(app) as client:
        # Refused when neovim_enabled is False
        disabled_res = client.post(
            "/api/projects/demo/editor/open",
            json={"repo": "demo-repo", "path": "one.py"},
        )
        assert disabled_res.status_code == 400
        assert "disabled" in disabled_res.json()["detail"].lower()

        if not shutil.which("nvim"):
            pytest.skip("nvim binary not installed on PATH")

        # Enable embedded Neovim in clean mode
        save_settings(
            {
                "editor": {
                    "neovim_enabled": True,
                    "neovim_config_mode": "clean",
                }
            }
        )

        # Reject path traversal outside worktree
        bad_path = client.post(
            "/api/projects/demo/editor/open",
            json={"repo": "demo-repo", "path": "../../etc/passwd"},
        )
        assert bad_path.status_code == 400

        # Open file one.py -> spawns a fresh Neovim PTY session
        open1 = client.post(
            "/api/projects/demo/editor/open",
            json={"repo": "demo-repo", "path": "one.py", "cols": 100, "rows": 30},
        )
        assert open1.status_code == 200, open1.text
        body1 = open1.json()
        assert body1["reused"] is False
        sess1 = body1["session"]
        sid = sess1["id"]
        assert sess1["preset"] == "neovim"
        assert sess1["alive"] is True

        # Neovim editor session must NOT pollute Agent Terminal drawer list
        term_list = client.get("/api/projects/demo/terminals")
        assert term_list.status_code == 200
        assert term_list.json()["sessions"] == []

        # Wait for Neovim to create its --listen Unix socket
        raw_session = manager.get("demo", sid)
        assert raw_session is not None and raw_session.socket_path
        sock_path = Path(raw_session.socket_path)
        deadline = time.monotonic() + 5.0
        while not sock_path.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert sock_path.exists(), "Neovim --listen socket was not created in time"

        # Opening a second file in the same worktree reuses the warm Neovim session via --remote
        open2 = client.post(
            "/api/projects/demo/editor/open",
            json={"repo": "demo-repo", "path": "two.py"},
        )
        assert open2.status_code == 200, open2.text
        body2 = open2.json()
        assert body2["reused"] is True
        assert body2["session"]["id"] == sid

        # Close editor session and confirm socket cleanup
        del_res = client.delete(f"/api/projects/demo/editor/{sid}")
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True
        assert not sock_path.exists()
