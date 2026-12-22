"""Tells who is running a service: Dusk, or something else that Dusk must not touch unasked."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dusk.constants import get_home
from dusk.core.vault import VaultError
from dusk.registry import ProjectEntry
from dusk.runtime.manifest import ServiceSpec, _switch_targets, _with_dependencies, load_manifest
from dusk.runtime.processes import (
    _START_TIME_SLACK,
    _Proc,
    _process_table,
    _read_pid,
    _service_processes,
    port_open,
)

# Programs that publish container ports. One of them can hold the ports of every container.
_CONTAINER_EXE_RE = re.compile(r"docker|colima|lima|orbstack|vpnkit|gvproxy|podman", re.IGNORECASE)
_SHELLS = {"sh", "bash", "zsh", "dash", "fish", "ksh"}
_COMMAND_WIDTH = 300  # characters of a command line to show; the telling part is often at the end
# Processes the user agreed to stop, per service: rows of {"pid", "started"}.
Replace = dict[str, list[dict[str, Any]]]


@dataclass
class _Observed:
    """What is running for a service right now."""

    state: str  # "up": started by Dusk; "external": something else is there; "DOWN"
    pid: int | None = None
    # Started by Dusk for this service, but no longer reachable from the recorded PID.
    unrecorded: set[int] = field(default_factory=set)
    external: dict[str, Any] | None = None


def _pids_from(cmd: list[str]) -> set[int]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except OSError:
        return set()
    return {int(line) for line in proc.stdout.split() if line.isdigit()}


def _ps_commands(pids: set[int], *, with_env: bool = False) -> dict[int, str]:
    if not pids:
        return {}
    flags = [] if not with_env else (["-E"] if sys.platform == "darwin" else ["e"])
    cmd = ["ps", *flags, "-ww", "-o", "pid=,command=", "-p", ",".join(map(str, sorted(pids)))]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", check=False)
    except OSError:
        return {}
    rows = (line.split(None, 1) for line in proc.stdout.splitlines())
    return {int(row[0]): row[1].strip() for row in rows if len(row) == 2 and row[0].isdigit()}


def _started_by_dusk_for(slug: str, service_name: str, pids: set[int]) -> set[int]:
    """PIDs that carry the variables Dusk sets on what it starts. Some programs hide them."""
    wanted = {f"DUSK_PROJECT={slug}", f"DUSK_SERVICE={service_name}"}
    return {pid for pid, text in _ps_commands(pids, with_env=True).items() if wanted <= set(text.split())}


def _dusk_service_of(pids: set[int], table: dict[int, _Proc]) -> tuple[str, str] | None:
    """The (project, service) whose recorded process group holds one of these PIDs."""
    for pid_file in (get_home() / "runtime").glob("*/pids/*.pid"):
        slug, name = pid_file.parent.parent.name, pid_file.stem
        leader = _read_pid(slug, name)
        in_group = {pid for pid in pids if pid in table and table[pid].pgid == leader}
        if in_group & _service_processes(slug, name, table):
            return slug, name
    return None


def _container_on_port(port: int) -> str | None:
    try:
        proc = subprocess.run(
            ["docker", "ps", "--filter", f"publish={port}", "--format", "{{.Names}}"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    names = proc.stdout.split()
    return names[0] if proc.returncode == 0 and names else None


def _is_container_runtime(command: str) -> bool:
    exe = command.split(" ", 1)[0]
    # Colima and Lima publish ports through an ssh process, whose title holds the socket path.
    return bool(_CONTAINER_EXE_RE.search(command if Path(exe).name.rstrip(":") == "ssh" else exe))


def _is_shell(command: str) -> bool:
    return Path(command.split(" ", 1)[0]).name.lstrip("-") in _SHELLS


def _describe_external(svc: ServiceSpec, pids: set[int], table: dict[int, _Proc]) -> dict[str, Any]:
    """Details of processes Dusk did not start, and whether it may offer to stop them."""
    commands = _ps_commands(pids)
    # Show the topmost processes only: a worker pool can have a dozen identical children.
    top = sorted(pid for pid in pids if table[pid].ppid not in pids)
    listed = "; ".join(f"pid {pid}: {commands.get(pid, '?')[:_COMMAND_WIDTH]}" for pid in top)
    container = None
    stoppable = False
    if svc.port:
        from_runtime = any(_is_container_runtime(command) for command in commands.values())
        if from_runtime or not pids:
            container = _container_on_port(svc.port)
        dusk_service = _dusk_service_of(pids, table)
        if container:
            reason = f"port {svc.port} is published by container '{container}' (`docker stop {container}` frees it)"
        elif from_runtime:
            reason = f"port {svc.port} is published by a container runtime, which Dusk will not stop ({listed})"
        elif dusk_service:
            slug, name = dusk_service
            reason = f"port {svc.port} is used by Dusk service '{name}' (`dusk run stop {name} -p {slug}` frees it)"
        elif not pids:
            reason = f"port {svc.port} is in use, but Dusk cannot see which process holds it"
        elif pids & _own_ancestry(table):
            reason = f"port {svc.port} is used by the process running this command ({listed})"
        else:
            reason = f"port {svc.port} is used by something Dusk did not start ({listed})"
            stoppable = True
    else:
        reason = f"already running, but Dusk did not start it ({listed})"
        stoppable = True
    return {
        "reason": reason,
        "container": container,
        "stoppable": stoppable,
        "processes": [
            {"pid": pid, "started": table[pid].started, "command": commands.get(pid, "?")[:_COMMAND_WIDTH]} for pid in top
        ],
    }


def _own_ancestry(table: dict[int, _Proc]) -> set[int]:
    """This process and its parents, such as the shell or agent that ran the command."""
    found: set[int] = set()
    pid = os.getpid()
    while pid in table and pid > 1 and pid not in found:
        found.add(pid)
        pid = table[pid].ppid
    return found


def _observe(
    entry: ProjectEntry, svc: ServiceSpec, table: dict[int, _Proc] | None = None, *, before_restart: bool = False
) -> _Observed:
    """Decide who runs a service by where its processes came from, not by what they look like.

    With `before_restart`, also look for something else in the way while Dusk's own copy is up:
    it would block the new copy once the old one has stopped.
    """
    if table is None:
        table = _process_table()
    ours = _service_processes(entry.slug, svc.name, table)
    leader = _read_pid(entry.slug, svc.name)
    managed = _Observed("up", leader) if leader in ours else None
    if managed and not before_restart:
        return managed

    if svc.port:
        if not port_open(svc.port):
            return managed or _Observed("DOWN")
        found = _pids_from(["lsof", "-nP", f"-tiTCP:{svc.port}", "-sTCP:LISTEN"]) & set(table)
        if found & ours:
            return managed or _Observed("up", min(found & ours))
    else:
        # Nothing but the command line can identify a worker that Dusk did not start.
        found = _pids_from(["pgrep", "-f", svc.process_pattern]) & set(table) if svc.process_pattern else set()
        found -= ours | _own_ancestry(table)
        # A shell that only mentions the worker is not the worker. One that runs it has it as a child.
        found -= {pid for pid, command in _ps_commands(found).items() if _is_shell(command)}
        if not found:
            return managed or _Observed("DOWN")

    unrecorded = _started_by_dusk_for(entry.slug, svc.name, found)
    if unrecorded:
        return managed or _Observed("up", min(unrecorded), unrecorded=unrecorded)
    external = _describe_external(svc, found, table)
    if managed:
        managed.external = external
        return managed
    return _Observed("external", external=external)


def runtime_externals(
    entry: ProjectEntry,
    services: list[str] | None = None,
    *,
    before_restart: bool = False,
    include_group: bool = False,
    include_deps: bool = False,
) -> list[dict[str, Any]]:
    """Processes Dusk did not start that are in the way of these services (default: all).

    Use `before_restart` for a restart or switch, where Dusk's own copy is about to stop.
    Ask the user about each row that is `stoppable`, then pass its `processes` back in the
    `replace` argument of `runtime_up`, `runtime_restart` or `runtime_switch`.
    """
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        return []
    names = services or list(manifest.services)
    if include_group:
        names = [svc.name for name in names for svc in _switch_targets(manifest, name, True)]
    if include_deps:
        needed = _with_dependencies(manifest, names)
        names = [name for name in manifest.services if name in needed]
    table = _process_table()
    rows: list[dict[str, Any]] = []
    for name in names:
        svc = manifest.services.get(name)
        observed = _observe(entry, svc, table, before_restart=before_restart) if svc else None
        if svc and observed and observed.external:
            rows.append({"service": svc.name, "port": svc.port, "optional": svc.optional, **observed.external})
    return rows


def _is_approved(external: dict[str, Any], approved: list[dict[str, Any]] | None) -> bool:
    """True if every process in the way is one the user agreed to stop, not a newer one."""
    agreed = {int(row["pid"]): float(row["started"]) for row in approved or []}
    return bool(external["stoppable"]) and all(
        row["pid"] in agreed and abs(agreed[row["pid"]] - row["started"]) <= _START_TIME_SLACK
        for row in external["processes"]
    )


def _refuse_unapproved(entry: ProjectEntry, services: list[ServiceSpec], replace: Replace | None) -> None:
    """Fail before anything is stopped if a service is blocked by a process the user did not approve."""
    table = _process_table()
    for svc in services:
        external = _observe(entry, svc, table, before_restart=True).external
        if external and not _is_approved(external, (replace or {}).get(svc.name)):
            raise VaultError(f"'{svc.name}' was left as it is: {external['reason']}")
