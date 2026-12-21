"""Persistent user-level Dusk settings stored at <DUSK_HOME>/settings.json."""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from dusk.constants import get_home
from dusk.core.vault import VaultError, write_atomic


DEFAULT_FONT_FAMILY = (
    '"IntoneMono Nerd Font Mono", "JetBrainsMono Nerd Font", "MesloLGS NF", '
    '"SF Mono", Menlo, Monaco, "Cascadia Code", Consolas, monospace'
)

VALID_NVIM_CONFIG_MODES = ("default", "appname", "custom_init", "clean")

DEFAULT_SETTINGS: dict[str, Any] = {
    "version": 1,
    "editor": {
        "neovim_enabled": False,
        "neovim_binary": "",
        "neovim_config_mode": "default",
        "neovim_appname": "",
        "neovim_config_path": "",
        "terminal_font_family": DEFAULT_FONT_FAMILY,
        "terminal_font_size": 13,
    },
    "defaults": {
        "agent_preset": "agy",
    },
}


def get_settings_path() -> Path:
    return get_home() / "settings.json"


def _merge_defaults(raw: dict[str, Any] | None) -> dict[str, Any]:
    merged = copy.deepcopy(DEFAULT_SETTINGS)
    if not isinstance(raw, dict):
        return merged

    ed = raw.get("editor")
    if isinstance(ed, dict):
        if "neovim_enabled" in ed:
            merged["editor"]["neovim_enabled"] = bool(ed["neovim_enabled"])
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


def load_settings(path: Path | None = None) -> dict[str, Any]:
    target = (path or get_settings_path()).expanduser().resolve()
    if not target.is_file():
        return copy.deepcopy(DEFAULT_SETTINGS)
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULT_SETTINGS)
    return _merge_defaults(raw)


def save_settings(updates: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    target = (path or get_settings_path()).expanduser().resolve()
    current = load_settings(target)
    if isinstance(updates.get("editor"), dict):
        current["editor"].update(updates["editor"])
    if isinstance(updates.get("defaults"), dict):
        current["defaults"].update(updates["defaults"])
    normalized = _merge_defaults(current)

    # Validate config path if custom_init is chosen and non-empty
    ed = normalized["editor"]
    if ed["neovim_config_mode"] == "custom_init" and ed["neovim_config_path"]:
        cfg_path = Path(ed["neovim_config_path"]).expanduser().resolve()
        if not cfg_path.exists():
            raise VaultError(f"Neovim config path does not exist: {cfg_path}")
        ed["neovim_config_path"] = str(cfg_path)

    target.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(target, json.dumps(normalized, indent=2) + "\n")
    return normalized


def resolve_neovim_binary(binary_override: str = "") -> str | None:
    candidate = binary_override.strip() or "nvim"
    found = shutil.which(candidate)
    if found:
        return found
    p = Path(candidate).expanduser()
    if p.is_file():
        return str(p.resolve())
    return None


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
        raise VaultError("Neovim (`nvim`) is not installed or not found on PATH")

    mode = str(ed.get("neovim_config_mode") or "default")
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
            raise VaultError("Neovim config mode is 'custom_init' but no config path is set")
        cfg = Path(raw_cfg).expanduser().resolve()
        if not cfg.exists():
            raise VaultError(f"Neovim config path does not exist: {cfg}")
        if cfg.is_dir():
            init_lua = cfg / "init.lua"
            init_vim = cfg / "init.vim"
            if init_lua.is_file():
                cmd.extend(["-u", str(init_lua)])
            elif init_vim.is_file():
                cmd.extend(["-u", str(init_vim)])
            else:
                raise VaultError(f"No init.lua or init.vim found inside {cfg}")
            # If the directory lives under ~/.config/<name>, also set NVIM_APPNAME so plugins/rtp match
            xdg_config = (Path.home() / ".config").resolve()
            if cfg.parent.resolve() == xdg_config:
                extra_env["NVIM_APPNAME"] = cfg.name
        else:
            cmd.extend(["-u", str(cfg)])

    if file_path is not None:
        cmd.append(str(file_path))

    return cmd, extra_env
