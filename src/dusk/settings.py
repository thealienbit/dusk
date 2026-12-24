"""Dusk's settings, kept in the `app_settings` table of Dusk's database.

Versions before the database kept them in `settings.json`, imported once (migration 0003).
The settings are returned as the same dict the web UI has always used.
"""

from __future__ import annotations

import copy
import functools
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from dusk.common.errors import DuskError
from dusk.common.files import write_atomic
from dusk.constants import get_home
from dusk.db import session, transaction
from dusk.db.models import AppSettings


DEFAULT_FONT_FAMILY = (
    '"JetBrains Mono", "JetBrainsMono Nerd Font", "AdwaitaMono Nerd Font", '
    '"Symbols Nerd Font Mono", "MesloLGS NF", "SF Mono", Menlo, Monaco, Consolas, monospace'
)

VALID_NVIM_CONFIG_MODES = ("default", "appname", "custom_init", "clean")
VALID_CODE_EDITORS = ("codemirror", "neovim", "vscode")
VALID_THEMES = ("light", "dark")
VALID_DARK_THEMES = ("dark", "dim")

DEFAULT_SETTINGS: dict[str, Any] = {
    "version": 1,
    "editor": {
        "code_editor": "codemirror",
        "neovim_enabled": False,
        "neovim_binary": "",
        "neovim_config_mode": "default",
        "neovim_appname": "",
        "neovim_config_path": "",
        "neovim_restore_session": True,
        "vscode_binary": "",
        "terminal_font_family": DEFAULT_FONT_FAMILY,
        "terminal_font_size": 13,
    },
    "defaults": {
        "agent_preset": "agy",
    },
}


def _merge_defaults(raw: dict[str, Any] | None) -> dict[str, Any]:
    merged = copy.deepcopy(DEFAULT_SETTINGS)
    if not isinstance(raw, dict):
        return merged

    ed = raw.get("editor")
    if isinstance(ed, dict):
        if "code_editor" in ed:
            choice = str(ed["code_editor"] or "codemirror").strip().lower()
            if choice in VALID_CODE_EDITORS:
                merged["editor"]["code_editor"] = choice
                merged["editor"]["neovim_enabled"] = choice == "neovim"
        elif "neovim_enabled" in ed:
            enabled = bool(ed["neovim_enabled"])
            merged["editor"]["neovim_enabled"] = enabled
            merged["editor"]["code_editor"] = "neovim" if enabled else "codemirror"
        if "neovim_binary" in ed:
            merged["editor"]["neovim_binary"] = str(ed["neovim_binary"] or "").strip()
        if "neovim_config_mode" in ed:
            mode = str(ed["neovim_config_mode"] or "default").strip()
            if mode in VALID_NVIM_CONFIG_MODES:
                merged["editor"]["neovim_config_mode"] = mode
        if "neovim_appname" in ed:
            merged["editor"]["neovim_appname"] = str(ed["neovim_appname"] or "").strip()
        if "neovim_config_path" in ed:
            merged["editor"]["neovim_config_path"] = str(ed["neovim_config_path"] or "").strip()
        if "neovim_restore_session" in ed:
            merged["editor"]["neovim_restore_session"] = bool(ed["neovim_restore_session"])
        if "vscode_binary" in ed:
            merged["editor"]["vscode_binary"] = str(ed["vscode_binary"] or "").strip()
        if "terminal_font_family" in ed and str(ed["terminal_font_family"]).strip():
            merged["editor"]["terminal_font_family"] = str(ed["terminal_font_family"]).strip()
        if "terminal_font_size" in ed:
            try:
                size = int(ed["terminal_font_size"])
                merged["editor"]["terminal_font_size"] = max(10, min(size, 22))
            except (TypeError, ValueError):
                pass

    defs = raw.get("defaults")
    if isinstance(defs, dict):
        if "agent_preset" in defs and str(defs["agent_preset"]).strip():
            merged["defaults"]["agent_preset"] = str(defs["agent_preset"]).strip()

    return merged


def _settings_dict(row: AppSettings | None) -> dict[str, Any]:
    if row is None:
        return copy.deepcopy(DEFAULT_SETTINGS)
    return {
        "version": 1,
        "editor": {
            "code_editor": row.code_editor,
            "neovim_enabled": row.code_editor == "neovim",
            "neovim_binary": row.neovim_binary,
            "neovim_config_mode": row.neovim_config_mode,
            "neovim_appname": row.neovim_appname,
            "neovim_config_path": row.neovim_config_path,
            "neovim_restore_session": bool(row.neovim_restore_session),
            "vscode_binary": row.vscode_binary,
            "terminal_font_family": row.terminal_font_family,
            "terminal_font_size": row.terminal_font_size,
        },
        "defaults": {"agent_preset": row.default_agent_preset},
    }


def load_settings() -> dict[str, Any]:
    with session() as s:
        return _settings_dict(s.get(AppSettings, 1))


def save_settings(updates: dict[str, Any]) -> dict[str, Any]:
    """Change some settings; fields not in `updates` keep their values."""
    with transaction() as s:
        row = s.get(AppSettings, 1)
        current = _settings_dict(row)
        if isinstance(updates.get("editor"), dict):
            ed_updates = dict(updates["editor"])
            # Keep code_editor and neovim_enabled synchronized if only one was sent
            if "code_editor" in ed_updates and "neovim_enabled" not in ed_updates:
                ed_updates["neovim_enabled"] = str(ed_updates["code_editor"]).strip().lower() == "neovim"
            elif "neovim_enabled" in ed_updates and "code_editor" not in ed_updates:
                ed_updates["code_editor"] = "neovim" if bool(ed_updates["neovim_enabled"]) else "codemirror"
            current["editor"].update(ed_updates)
        if isinstance(updates.get("defaults"), dict):
            current["defaults"].update(updates["defaults"])
        normalized = _merge_defaults(current)

        # Validate config path if custom_init is chosen and non-empty
        ed = normalized["editor"]
        if ed["neovim_config_mode"] == "custom_init" and ed["neovim_config_path"]:
            cfg_path = Path(ed["neovim_config_path"]).expanduser().resolve()
            if not cfg_path.exists():
                raise DuskError(f"Neovim config path does not exist: {cfg_path}")
            ed["neovim_config_path"] = str(cfg_path)

        if row is None:
            row = AppSettings(id=1)
            s.add(row)
        row.code_editor = ed["code_editor"]
        row.neovim_binary = ed["neovim_binary"]
        row.neovim_config_mode = ed["neovim_config_mode"]
        row.neovim_appname = ed["neovim_appname"]
        row.neovim_config_path = ed["neovim_config_path"]
        row.neovim_restore_session = ed["neovim_restore_session"]
        row.vscode_binary = ed["vscode_binary"]
        row.terminal_font_family = ed["terminal_font_family"]
        row.terminal_font_size = ed["terminal_font_size"]
        row.default_agent_preset = normalized["defaults"]["agent_preset"]
    return normalized


def load_appearance() -> dict[str, str | None]:
    """The theme (light or dark) and the dark variant (dark or dim); None until first saved."""
    with session() as s:
        row = s.get(AppSettings, 1)
        return {
            "theme": row.theme if row else None,
            "dark_theme": row.dark_theme if row else None,
        }


def save_appearance(updates: dict[str, Any]) -> dict[str, str | None]:
    """Change the theme or the dark variant; a field not sent keeps its value."""
    if not isinstance(updates, dict):
        raise DuskError("appearance must be an object")
    unknown = set(updates) - {"theme", "dark_theme"}
    if unknown:
        raise DuskError(f"Unknown appearance field(s): {', '.join(sorted(unknown))}")
    if "theme" in updates and updates["theme"] not in VALID_THEMES:
        raise DuskError(f"theme must be one of {', '.join(VALID_THEMES)}")
    if "dark_theme" in updates and updates["dark_theme"] not in VALID_DARK_THEMES:
        raise DuskError(f"dark_theme must be one of {', '.join(VALID_DARK_THEMES)}")
    with transaction() as s:
        row = s.get(AppSettings, 1)
        if row is None:
            # Settings were never saved: start the row from the defaults.
            defaults = _merge_defaults(None)
            ed = defaults["editor"]
            row = AppSettings(
                id=1,
                code_editor=ed["code_editor"],
                neovim_binary=ed["neovim_binary"],
                neovim_config_mode=ed["neovim_config_mode"],
                neovim_appname=ed["neovim_appname"],
                neovim_config_path=ed["neovim_config_path"],
                neovim_restore_session=ed["neovim_restore_session"],
                vscode_binary=ed["vscode_binary"],
                terminal_font_family=ed["terminal_font_family"],
                terminal_font_size=ed["terminal_font_size"],
                default_agent_preset=defaults["defaults"]["agent_preset"],
            )
            s.add(row)
        if "theme" in updates:
            row.theme = updates["theme"]
        if "dark_theme" in updates:
            row.dark_theme = updates["dark_theme"]
        return {"theme": row.theme, "dark_theme": row.dark_theme}


def _resolve_binary(binary_override: str, default: str) -> str | None:
    candidate = binary_override.strip() or default
    found = shutil.which(candidate)
    if found:
        return found
    p = Path(candidate).expanduser()
    if p.is_file():
        return str(p.resolve())
    return None


def resolve_neovim_binary(binary_override: str = "") -> str | None:
    return _resolve_binary(binary_override, "nvim")


def detect_neovim(binary_override: str = "") -> dict[str, Any]:
    binary = resolve_neovim_binary(binary_override)
    if not binary:
        return {"available": False, "binary": None, "version": None}
    version = None
    try:
        proc = subprocess.run([binary, "--version"], capture_output=True, text=True, check=False, timeout=3)
        if proc.returncode == 0 and proc.stdout:
            version = proc.stdout.splitlines()[0].strip()
    except Exception:
        pass
    return {"available": True, "binary": binary, "version": version}


def get_vscode_dir() -> Path:
    """Where Dusk keeps VS Code's settings, extensions and log."""
    return get_home() / "vscode"


# Variables that change what code-server does, or that belong to the program Dusk was started from.
_VSCODE_ENV_DROPPED = {
    "CLAUDECODE",
    "ELECTRON_RUN_AS_NODE",
    "GITHUB_TOKEN",  # code-server would put it in the page it serves
    "HASHED_PASSWORD",
    "PASSWORD",
    "PORT",
    "TERM_PROGRAM",
    "TERM_PROGRAM_VERSION",
}


def vscode_env() -> dict[str, str]:
    """The environment for every code-server command.

    code-server writes a config file even for `--version`, so this points it at Dusk's own.
    VSCODE_ variables are dropped because in a VS Code terminal they make code-server open files
    in that VS Code instead of starting.
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in _VSCODE_ENV_DROPPED and not key.startswith(("VSCODE_", "CODE_SERVER_", "CS_DISABLE_"))
    }
    config = get_vscode_dir() / "config.yaml"
    if not config.is_file():
        config.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_atomic(config, "auth: password\n")
    env["CODE_SERVER_CONFIG"] = str(config)
    return env


def resolve_vscode_binary(binary_override: str = "") -> str | None:
    return _resolve_binary(binary_override, "code-server")


@functools.lru_cache(maxsize=8)
def _vscode_version(binary: str, _modified: float) -> str | None:
    """Kept in memory until the program changes, because asking takes a few hundred ms."""
    proc = subprocess.run(
        [binary, "--version"], capture_output=True, text=True, check=False, timeout=10, env=vscode_env()
    )
    words = proc.stdout.split() if proc.returncode == 0 else []
    return f"code-server {words[0]}" if words else None


def detect_vscode(binary_override: str = "") -> dict[str, Any]:
    binary = resolve_vscode_binary(binary_override)
    if not binary:
        return {"available": False, "binary": None, "version": None}
    try:
        version = _vscode_version(binary, os.path.getmtime(binary))
    except (OSError, subprocess.SubprocessError):
        version = None
    return {"available": True, "binary": binary, "version": version}


_NVIM_RESTORE_SESSION_CMD = (
    "lua vim.schedule(function() "
    "local ok, p = pcall(require, 'persistence'); "
    "if ok and type(p.load) == 'function' then p.load(); return end; "
    "if vim.fn.filereadable('Session.vim') == 1 then vim.cmd('silent! source Session.vim') end "
    "end)"
)


def build_neovim_launch(
    settings: dict[str, Any],
    *,
    socket_path: Path,
    file_path: Path | None = None,
) -> tuple[list[str], dict[str, str]]:
    """Build the argv and extra env vars for launching Neovim according to user settings."""
    ed = settings.get("editor") or {}
    binary = resolve_neovim_binary(str(ed.get("neovim_binary") or ""))
    if not binary:
        raise DuskError("Neovim (`nvim`) is not installed or not found on PATH")

    mode = str(ed.get("neovim_config_mode") or "default")
    restore_session = bool(ed.get("neovim_restore_session", True))
    cmd: list[str] = [binary, "--listen", str(socket_path)]
    extra_env: dict[str, str] = {}

    if mode == "clean":
        cmd.append("--clean")
    elif mode == "appname":
        appname = str(ed.get("neovim_appname") or "").strip()
        if appname:
            extra_env["NVIM_APPNAME"] = appname
    elif mode == "custom_init":
        raw_cfg = str(ed.get("neovim_config_path") or "").strip()
        if not raw_cfg:
            raise DuskError("Neovim config mode is 'custom_init' but no config path is set")
        cfg = Path(raw_cfg).expanduser().resolve()
        if not cfg.exists():
            raise DuskError(f"Neovim config path does not exist: {cfg}")
        if cfg.is_dir():
            init_lua = cfg / "init.lua"
            init_vim = cfg / "init.vim"
            if init_lua.is_file():
                cmd.extend(["-u", str(init_lua)])
            elif init_vim.is_file():
                cmd.extend(["-u", str(init_vim)])
            else:
                raise DuskError(f"No init.lua or init.vim found inside {cfg}")
            # If the directory lives under ~/.config/<name>, also set NVIM_APPNAME so plugins/rtp match
            xdg_config = (Path.home() / ".config").resolve()
            if cfg.parent.resolve() == xdg_config:
                extra_env["NVIM_APPNAME"] = cfg.name
        else:
            cmd.extend(["-u", str(cfg)])

    if file_path is not None:
        cmd.append(str(file_path))
    elif restore_session and mode != "clean":
        cmd.extend(["-c", _NVIM_RESTORE_SESSION_CMD])

    return cmd, extra_env
