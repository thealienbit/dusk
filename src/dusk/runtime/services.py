"""Starts and stops one service or one infra entry."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dusk.core.vault import VaultError
from dusk.registry import ProjectEntry
from dusk.runtime.envs import _interpolate, _parse_env_file, ensure_service_links
from dusk.runtime.manifest import InfraSpec, RuntimeManifest, ServiceSpec
from dusk.runtime.ownership import _is_approved, _observe
from dusk.runtime.processes import (
    _http_answers,
    _is_same_process,
    _process_table,
    _service_processes,
    _stop_managed_processes,
    _terminate,
    _with_descendants,
    port_open,
    wait_port,
)
from dusk.runtime.state import _append_log, service_log_path, service_pid_path, shared_env_path
from dusk.runtime.worktrees import _record_worktree, _resolve_worktree, _saved_worktree

_LOG_TAIL_LINES = 5  # lines of a service's log to quote when it fails to start
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def _start_infra_one(entry: ProjectEntry, inf: InfraSpec) -> dict[str, Any]:
    if inf.port and port_open(inf.port):
        return {"name": inf.name, "action": "already_up", "port": inf.port}
    cwd = entry.vault_path
    if inf.source:
        spec = entry.source_configs.get(inf.source)
        if spec is None or not spec.path.is_dir():
            if inf.optional:
                return {"name": inf.name, "action": "skipped", "reason": f"missing source '{inf.source}'"}
            raise VaultError(f"infra.{inf.name}: source '{inf.source}' not found")
        cwd = (spec.path / inf.workdir).resolve() if inf.workdir else spec.path.resolve()
    log_file = service_log_path(entry.slug, "infra")
    _append_log(log_file, f"Starting infra '{inf.name}': {inf.start}")
    with log_file.open("ab") as lf:
        proc = subprocess.run(
            ["/bin/sh", "-c", inf.start],
            cwd=str(cwd),
            stdout=lf,
            stderr=subprocess.STDOUT,
            check=False,
        )
    if proc.returncode != 0:
        if inf.optional:
            return {"name": inf.name, "action": "failed_optional", "returncode": proc.returncode}
        raise VaultError(f"infra '{inf.name}' failed to start (exit {proc.returncode}; see {log_file})")
    if inf.port:
        wait_port(inf.port, inf.timeout, f"infra.{inf.name}")
    return {"name": inf.name, "action": "started", "port": inf.port}


def _stop_infra_one(entry: ProjectEntry, inf: InfraSpec) -> dict[str, Any]:
    if not inf.stop:
        return {"name": inf.name, "action": "no_stop_command"}
    cwd = entry.vault_path
    if inf.source and inf.source in entry.source_configs and entry.source_configs[inf.source].path.is_dir():
        spec = entry.source_configs[inf.source]
        cwd = (spec.path / inf.workdir).resolve() if inf.workdir else spec.path.resolve()
    log_file = service_log_path(entry.slug, "infra")
    _append_log(log_file, f"Stopping infra '{inf.name}': {inf.stop}")
    with log_file.open("ab") as lf:
        subprocess.run(["/bin/sh", "-c", inf.stop], cwd=str(cwd), stdout=lf, stderr=subprocess.STDOUT, check=False)
    return {"name": inf.name, "action": "stopped"}


@dataclass
class _Launch:
    """A service that was just started, and where its own log output begins."""

    svc: ServiceSpec
    proc: subprocess.Popen[bytes]
    started: float
    log_file: Path
    log_start: int


def _start_error(launch: _Launch, problem: str) -> VaultError:
    """What went wrong, the last lines the service logged in this run, and where the log is."""
    with launch.log_file.open("rb") as fh:
        size = fh.seek(0, os.SEEK_END)
        fh.seek(max(launch.log_start, size - 8192))
        text = _ANSI_RE.sub("", fh.read().decode("utf-8", errors="replace"))
    tail = [line.strip()[:200] for line in text.splitlines() if line.strip()][-_LOG_TAIL_LINES:]
    return VaultError("\n  ".join([f"{launch.svc.name} {problem}", *tail, f"Log: {launch.log_file}"]))


def _raise_if_exited(slug: str, launch: _Launch) -> None:
    # Ask the process itself. Until its exit status is collected, a dead child still has a PID.
    code = launch.proc.poll()
    if code is None:
        return
    has_port = launch.svc.port or launch.svc.health_url
    if has_port and _service_processes(slug, launch.svc.name, _process_table()):
        return  # the command left the real server in the background, so keep waiting for its port
    how = f"was killed by {signal.Signals(-code).name}" if code < 0 else f"exited with code {code}"
    raise _start_error(launch, f"{how} after {time.monotonic() - launch.started:.1f}s")


def _wait_until_started(slug: str, launch: _Launch) -> None:
    """Wait for a service's health URL or port; without either, watch that it stays up for a while."""
    svc = launch.svc
    if svc.health_url or svc.port:
        deadline = launch.started + max(1, svc.start_timeout)
        while True:
            _raise_if_exited(slug, launch)
            if _http_answers(svc.health_url) if svc.health_url else port_open(svc.port or 0):
                return
            if time.monotonic() >= deadline:
                missing = f"respond at {svc.health_url}" if svc.health_url else f"open port :{svc.port}"
                raise _start_error(launch, f"did not {missing} within {svc.start_timeout}s")
            time.sleep(0.5)

    deadline = launch.started + svc.start_grace
    while True:
        _raise_if_exited(slug, launch)
        left = deadline - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(0.2, left))


def _confirm_dependencies(
    slug: str, svc: ServiceSpec, pending: list[_Launch], rows: list[dict[str, Any]]
) -> None:
    """Finish watching the workers a service depends on, before that service starts."""
    needed = [launch for launch in pending if launch.svc.name in svc.depends_on]
    pending[:] = [launch for launch in pending if launch not in needed]
    _confirm_workers(slug, needed, rows)


def _confirm_workers(slug: str, pending: list[_Launch], rows: list[dict[str, Any]]) -> None:
    """Watch workers that were started together, so the wait is shared. Updates rows of optional ones."""
    failures: list[str] = []
    for launch in pending:
        try:
            _wait_until_started(slug, launch)
        except VaultError as exc:
            if not launch.svc.optional:
                failures.append(str(exc))
                continue
            row = next(row for row in rows if row["name"] == launch.svc.name)
            row.update(action="failed_optional", reason=str(exc))
    if failures:
        raise VaultError("\n".join(failures))


def start_service(
    entry: ProjectEntry,
    manifest: RuntimeManifest,
    service_name: str,
    *,
    worktree_arg: str | None = None,
    replace: list[dict[str, Any]] | None = None,
    pending: list[_Launch] | None = None,
) -> dict[str, Any]:
    """Start one service and wait until it is up.

    With `pending`, a service without a port is added to that list instead of being watched here.
    Pass the list to `_confirm_workers` once everything has been started.
    """
    svc = manifest.services.get(service_name)
    if svc is None:
        raise VaultError(f"Unknown service '{service_name}'. Available: {', '.join(manifest.services)}")

    observed = _observe(entry, svc)
    if observed.state == "up":
        return {"name": svc.name, "action": "already_running", "pid": observed.pid}
    external = observed.external
    if external and not _is_approved(external, replace):
        return {"name": svc.name, "action": "skipped_external", "reason": external["reason"]}

    try:
        wt_path = (
            _resolve_worktree(entry, svc.source, worktree_arg)
            if worktree_arg is not None
            else _saved_worktree(entry, entry.slug, svc)
        )
    except VaultError as exc:
        if svc.optional:
            return {"name": svc.name, "action": "skipped_optional", "reason": str(exc)}
        raise

    workdir = (wt_path / svc.workdir).resolve() if svc.workdir else wt_path
    if not workdir.is_dir():
        if svc.optional:
            return {"name": svc.name, "action": "skipped_optional", "reason": f"missing workdir {workdir}"}
        raise VaultError(f"Service '{svc.name}' workdir does not exist: {workdir}")

    try:
        linked = ensure_service_links(entry.slug, svc, wt_path)
    except VaultError as exc:
        if svc.optional:
            return {"name": svc.name, "action": "skipped_optional", "reason": str(exc)}
        raise

    env = os.environ.copy()
    if svc.env_file:
        ef_path = shared_env_path(entry.slug, svc.env_file)
        if not ef_path.is_file():
            if svc.optional:
                return {
                    "name": svc.name,
                    "action": "skipped_optional",
                    "reason": f"missing shared env {ef_path}",
                }
            raise VaultError(f"Missing shared env file '{ef_path}' required by '{svc.name}'")
        env.update(_parse_env_file(ef_path))

    for k, v in svc.env.items():
        env[k] = _interpolate(v, entry=entry, worktree=wt_path, workdir=workdir, port=svc.port)
    env["DUSK_PROJECT"] = entry.slug
    env["DUSK_SERVICE"] = svc.name
    env["DUSK_WORKTREE"] = str(wt_path)

    cmd = _interpolate(svc.command, entry=entry, worktree=wt_path, workdir=workdir, port=svc.port)
    log_file = service_log_path(entry.slug, svc.name)

    # Children of a crashed run can still be alive. Starting now would overwrite the only
    # record of them, so stop them first.
    _, left = _stop_managed_processes(entry.slug, svc.name, svc.stop_timeout)
    if left:
        reason = f"processes from the previous run would not stop: pids {', '.join(map(str, left))}"
        if svc.optional:
            return {"name": svc.name, "action": "skipped_optional", "reason": reason}
        raise VaultError(f"Service '{svc.name}' not started: {reason}")

    if external:
        agreed = {row["pid"]: row["started"] for row in external["processes"]}
        _append_log(log_file, f"Stopping processes Dusk did not start, as agreed: {external['reason']}")
        _terminate(
            lambda table: _with_descendants(
                {pid for pid, started in agreed.items() if _is_same_process(pid, started, table)}, table
            ),
            svc.stop_timeout,
        )
        still_there = _observe(entry, svc).external
        if still_there:
            return {"name": svc.name, "action": "skipped_external", "reason": still_there["reason"]}

    _append_log(log_file, f"Starting '{svc.name}' in {workdir} (worktree={wt_path}): {cmd}")

    log_start = log_file.stat().st_size
    with log_file.open("ab") as lf:
        proc = subprocess.Popen(
            ["/bin/sh", "-c", cmd],
            cwd=str(workdir),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=lf,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )

    service_pid_path(entry.slug, svc.name).write_text(f"{proc.pid}\n", encoding="utf-8")
    _record_worktree(entry.slug, svc.name, wt_path)

    launch = _Launch(svc, proc, time.monotonic(), log_file, log_start)
    if pending is not None and not (svc.port or svc.health_url):
        pending.append(launch)
    else:
        try:
            _wait_until_started(entry.slug, launch)
        except VaultError as exc:
            if not svc.optional:
                raise
            return {"name": svc.name, "action": "failed_optional", "pid": proc.pid, "reason": str(exc)}

    return {
        "name": svc.name,
        "action": "started",
        "pid": proc.pid,
        "port": svc.port,
        "worktree": str(wt_path),
        "links_created": linked,
    }


def stop_service(entry: ProjectEntry, manifest: RuntimeManifest, service_name: str) -> dict[str, Any]:
    svc = manifest.services.get(service_name)
    if svc is None:
        raise VaultError(f"Unknown service '{service_name}'")

    notes: list[str] = []
    if svc.stop_command:
        wt_path = _saved_worktree(entry, entry.slug, svc)
        workdir = (wt_path / svc.workdir).resolve() if svc.workdir else wt_path
        stop_cmd = _interpolate(
            svc.stop_command, entry=entry, worktree=wt_path, workdir=workdir, port=svc.port
        )
        log_file = service_log_path(entry.slug, svc.name)
        _append_log(log_file, f"Running stop_command for '{svc.name}': {stop_cmd}")
        with log_file.open("ab") as lf:
            subprocess.run(
                ["/bin/sh", "-c", stop_cmd],
                cwd=str(workdir if workdir.is_dir() else wt_path),
                stdout=lf,
                stderr=subprocess.STDOUT,
                check=False,
            )

    stopped, left = _stop_managed_processes(entry.slug, svc.name, svc.stop_timeout)
    if left:
        notes.append(f"Still running after SIGKILL: pids {', '.join(map(str, left))}")
        return {"name": svc.name, "action": "stop_failed", "notes": notes}
    observed = _observe(entry, svc)
    if observed.unrecorded:
        lost = observed.unrecorded
        more, left = _terminate(lambda table: _with_descendants(lost & set(table), table), svc.stop_timeout)
        stopped += more
        if left:
            notes.append(f"Still running after SIGKILL: pids {', '.join(map(str, left))}")
            return {"name": svc.name, "action": "stop_failed", "notes": notes}
        observed = _observe(entry, svc)
    if stopped:
        notes.append(f"Stopped pids {', '.join(map(str, stopped))}")
    if observed.external:
        notes.append(f"Left alone: {observed.external['reason']}")
        if not stopped:
            return {"name": svc.name, "action": "left_external", "notes": notes}

    return {"name": svc.name, "action": "stopped", "notes": notes}
