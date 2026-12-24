"""Centralized branding and default path constants."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "dusk"
__version__ = "0.1.0"
ENV_HOME = "DUSK_HOME"
DEFAULT_UI_HOST = "127.0.0.1"
DEFAULT_UI_PORT = 4173


def get_home() -> Path:
    """Return the Dusk home directory (defaults to ~/.dusk, overridable via DUSK_HOME)."""
    override = os.environ.get(ENV_HOME)
    if override:
        return Path(override).expanduser().resolve()
    return (Path.home() / f".{APP_NAME}").resolve()


def get_vaults_dir() -> Path:
    return get_home() / "vaults"


def agent_log_path(record_id: str) -> Path:
    """An Antigravity tab's log, from which Dusk reads the conversation id back."""
    return get_home() / "agent-logs" / f"{record_id}.log"


def agent_task_path(record_id: str) -> Path:
    """What a background agent was told to do in one run."""
    return get_home() / "agent-runs" / f"{record_id}.md"


def agent_guide_path(record_id: str) -> Path:
    """What Dusk told the agent of a tab when it started (see `agentcontext/launch.py`)."""
    return get_home() / "agent-guides" / f"{record_id}.md"
