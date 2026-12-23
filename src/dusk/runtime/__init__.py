"""Declarative local runtime orchestrator with shared envs and per-service worktree switching.

Manifest (shareable, zero secrets):
    <vault>/_meta/runtime.yaml

Local state & secrets (never committed to git, survives deleting any worktree):
    <DUSK_HOME>/runtime/<project>/
        env/        shared .env files (chmod 0600)
        venvs/      optional shared virtualenvs
        logs/       <service>.log, infra.log
        runtime.lock  held while a command changes the runtime

Each service's worktree and the process Dusk started are in Dusk's database
(`runtime_services`, see records.py).

Modules, lowest first. Each one imports only from those above it:
    state.py      where Dusk keeps a project's local runtime files, and the lock that guards them
    records.py    each service's worktree and the process Dusk started, in Dusk's database
    manifest.py   reads and checks a project's `_meta/runtime.yaml`
    processes.py  finds the processes of a service and stops them. Also checks ports and health URLs
    ownership.py  who is running a service: Dusk, or something else
    envs.py       shared env files, variables in manifest values, and links from a worktree to shared files
    worktrees.py  which git worktree a service runs from
    services.py   starts and stops one service or one infra entry
    status.py     reports what is running, and reads service logs. Changes nothing
    commands.py   the commands that change what is running: up, down, restart, stop and switch
"""

from dusk.runtime.commands import (
    runtime_down,
    runtime_restart,
    runtime_stop,
    runtime_switch,
    runtime_up,
)
from dusk.runtime.envs import (
    init_shared_envs,
    list_shared_envs,
    read_shared_env_text,
    write_shared_env_text,
)
from dusk.runtime.manifest import (
    MANIFEST_REL_PATH,
    load_manifest,
    manifest_path,
    read_manifest_text,
    validate_manifest,
    write_manifest_text,
)
from dusk.runtime.ownership import runtime_externals
from dusk.runtime.state import StaleFileError, runtime_root, service_log_path, shared_env_path
from dusk.runtime.status import active_runtime_worktrees, read_service_logs, runtime_status

__all__ = [
    "MANIFEST_REL_PATH",
    "StaleFileError",
    "active_runtime_worktrees",
    "init_shared_envs",
    "list_shared_envs",
    "load_manifest",
    "manifest_path",
    "read_manifest_text",
    "read_service_logs",
    "read_shared_env_text",
    "runtime_down",
    "runtime_externals",
    "runtime_restart",
    "runtime_root",
    "runtime_status",
    "runtime_stop",
    "runtime_switch",
    "runtime_up",
    "service_log_path",
    "shared_env_path",
    "validate_manifest",
    "write_manifest_text",
    "write_shared_env_text",
]
