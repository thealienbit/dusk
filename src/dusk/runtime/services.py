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
from dusk.runtime.envs import ensure_service_links, interpolate
from dusk.runtime.manifest import MANIFEST_REL_PATH, InfraSpec, RuntimeManifest, ServiceSpec
from dusk.runtime.ownership import is_approved, observe
from dusk.runtime.processes import (
    http_answers,
    is_same_process,
    port_open,
    process_table,
    service_processes,
    stop_managed_processes,
    terminate,
    wait_port,
    with_descendants,
)
from dusk.runtime.state import append_log, rotate_log, service_log_path, service_pid_path
from dusk.runtime.worktrees import record_worktree, resolve_worktree, saved_worktree

_LOG_TAIL_LINES = 5  # lines of a service's log to quote when it fails to start
_INFRA_START_LIMIT = 600  # seconds an infra start command may run; a first image download is slow
_INFRA_STOP_WAIT = 10  # seconds a stuck infra start command gets to exit after SIGTERM
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def _infra_cwd(entry: ProjectEntry, inf: InfraSpec) -> Path | None:
    """The directory infra commands run in, or None if the source is not on this machine."""
    if not inf.source:
        return entry.vault_path
    spec = entry.source_configs.get(inf.source)
    if spec is None or not spec.path.is_dir():
        return None
    return (spec.path / inf.workdir).resolve() if inf.workdir else spec.path.resolve()


def start_infra_one(entry: ProjectEntry, inf: InfraSpec) -> dict[str, Any]:
    """Start one infra entry. A failure is returned as a row, so the caller can go on."""
    if inf.port and port_open(inf.port):
        return {"name": inf.name, "action": "already_up", "port": inf.port}
    cwd = _infra_cwd(entry, inf)
    if cwd is None and inf.optional:
        return {"name": inf.name, "action": "skipped", "reason": f"missing source '{inf.source}'"}
    try:
        if cwd is None:
            raise VaultError(f"{inf.name} needs source '{inf.source}', which was not found")
        if not cwd.is_dir():
            raise VaultError(f"{inf.name} needs directory {cwd}, which does not exist")
        _run_infra_start(entry.slug, inf, cwd)
    except VaultError as exc:
        return {"name": inf.name, "action": failed_action(inf), "reason": str(exc)}
    return {"name": inf.name, "action": "started", "port": inf.port}


def _run_infra_start(slug: str, inf: InfraSpec, cwd: Path) -> None:
    log_file = service_log_path(slug, "infra")
    rotate_log(log_file)
    append_log(log_file, f"Starting infra '{inf.name}': {inf.start}")
    log_start = log_file.stat().st_size
    with log_file.open("ab") as lf:
        proc = subprocess.Popen(
            ["/bin/sh", "-c", inf.start], cwd=str(cwd), stdout=lf, stderr=subprocess.STDOUT
        )
    try:
        code = proc.wait(_INFRA_START_LIMIT)
    except subprocess.TimeoutExpired:
        error = _start_error(
            inf.name,
            f"start command was stopped after {_INFRA_START_LIMIT / 60:g} minutes without finishing",
            log_file,
            log_start,
        )
        terminate(lambda table: with_descendants({proc.pid} & set(table), table), _INFRA_STOP_WAIT)
        proc.poll()
        raise error from None
    if code != 0:
        raise _start_error(inf.name, f"start command exited with code {code}", log_file, log_start)
    if inf.port:
        try:
            wait_port(inf.port, inf.timeout, inf.name)
        except VaultError as exc:
            raise _start_error(inf.name, str(exc).removeprefix(f"{inf.name} "), log_file, log_start) from None


def stop_infra_one(entry: ProjectEntry, inf: InfraSpec) -> dict[str, Any]:
    if not inf.stop:
        return {"name": inf.name, "action": "no_stop_command"}
    cwd = _infra_cwd(entry, inf) or entry.vault_path
    log_file = service_log_path(entry.slug, "infra")
    append_log(log_file, f"Stopping infra '{inf.name}': {inf.stop}")
    with log_file.open("ab") as lf:
        code = subprocess.run(
            ["/bin/sh", "-c", inf.stop], cwd=str(cwd), stdout=lf, stderr=subprocess.STDOUT, check=False
        ).returncode
    # A stop command may complain that there was nothing to stop. A closed port settles it.
    if code != 0 and not (inf.port and not port_open(inf.port)):
        note = f"stop command exited with code {code}. Log: {log_file}"
        return {"name": inf.name, "action": "stop_failed", "notes": [note]}
    return {"name": inf.name, "action": "stopped"}


def failed_action(spec: InfraSpec | ServiceSpec) -> str:
    return "failed_optional" if spec.optional else "failed"


@dataclass
class Launch:
    """A service that was just started, and where its own log output begins."""

    svc: ServiceSpec
    proc: subprocess.Popen[bytes]
    started: float
    log_file: Path
    log_start: int


def _start_error(name: str, problem: str, log_file: Path, log_start: int) -> VaultError:
    """What went wrong, the last lines logged since `log_start`, and where the log is."""
    with log_file.open("rb") as fh:
        size = fh.seek(0, os.SEEK_END)
        fh.seek(max(log_start, size - 8192))
        text = _ANSI_RE.sub("", fh.read().decode("utf-8", errors="replace"))
    tail = [line.strip()[:200] for line in text.splitlines() if line.strip()][-_LOG_TAIL_LINES:]
    return VaultError("\n  ".join([f"{name} {problem}", *tail, f"Log: {log_file}"]))


def _raise_if_exited(slug: str, launch: Launch) -> None:
    # Ask the process itself. Until its exit status is collected, a dead child still has a PID.
    code = launch.proc.poll()
    if code is None:
        return
    has_port = launch.svc.port or launch.svc.health_url
    if has_port and service_processes(slug, launch.svc.name, process_table()):
        return  # the command left the real server in the background, so keep waiting for its port
    how = f"was killed by {signal.Signals(-code).name}" if code < 0 else f"exited with code {code}"
    problem = f"{how} after {time.monotonic() - launch.started:.1f}s"
    raise _start_error(launch.svc.name, problem, launch.log_file, launch.log_start)


def _wait_until_started(slug: str, launch: Launch) -> None:
    """Wait for a service's health URL or port; without either, watch that it stays up for a while.

    A service that takes too long is stopped. Left running, it would look like one that works.
    """
    svc = launch.svc
    if svc.health_url or svc.port:
        deadline = launch.started + max(1, svc.start_timeout)
        while True:
            _raise_if_exited(slug, launch)
            if http_answers(svc.health_url) if svc.health_url else port_open(svc.port or 0):
                return
            if time.monotonic() >= deadline:
                missing = f"respond at {svc.health_url}" if svc.health_url else f"open port :{svc.port}"
                problem = (
                    f"did not {missing} within {svc.start_timeout}s, so Dusk stopped it. "
                    "Raise start_timeout if it needs longer."
                )
                error = _start_error(svc.name, problem, launch.log_file, launch.log_start)
                _, left = stop_managed_processes(slug, svc.name, svc.stop_timeout)
                if left:
                    pids = ", ".join(map(str, left))
                    raise VaultError(f"{error}\n  Still running after SIGKILL: pids {pids}")
                raise error
            time.sleep(0.5)

    deadline = launch.started + svc.start_grace
    while True:
        _raise_if_exited(slug, launch)
        left = deadline - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(0.2, left))


def confirm_dependencies(
    slug: str, svc: ServiceSpec, pending: list[Launch], rows: list[dict[str, Any]]
) -> None:
    """Finish watching the workers a service depends on, before that service starts."""
    needed = [launch for launch in pending if launch.svc.name in svc.depends_on]
    pending[:] = [launch for launch in pending if launch not in needed]
    confirm_workers(slug, needed, rows)


def confirm_workers(slug: str, pending: list[Launch], rows: list[dict[str, Any]]) -> None:
    """Watch workers that were started together, so the wait is shared. Updates the rows of failed ones."""
    for launch in pending:
        try:
            _wait_until_started(slug, launch)
        except VaultError as exc:
            row = next(row for row in rows if row["name"] == launch.svc.name)
            row.update(action=failed_action(launch.svc), reason=str(exc))


def start_service(
    entry: ProjectEntry,
    manifest: RuntimeManifest,
    service_name: str,
    *,
    worktree_arg: str | None = None,
    replace: list[dict[str, Any]] | None = None,
    pending: list[Launch] | None = None,
) -> dict[str, Any]:
    """Start one service and wait until it is up.

    With `pending`, a service without a port is added to that list instead of being watched here.
    Pass the list to `confirm_workers` once everything has been started.
    """
    svc = manifest.services.get(service_name)
    if svc is None:
        raise VaultError(f"Unknown service '{service_name}'. Available: {', '.join(manifest.services)}")

    observed = observe(entry, svc)
    if observed.state == "up":
        return {"name": svc.name, "action": "already_running", "pid": observed.pid}
    external = observed.external
    if external and not is_approved(external, replace):
        return {"name": svc.name, "action": "skipped_external", "reason": external["reason"]}

    try:
        wt_path = (
            resolve_worktree(entry, svc.source, worktree_arg)
            if worktree_arg is not None
            else saved_worktree(entry, entry.slug, svc)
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
    for k, v in svc.env.items():
        env[k] = interpolate(v, entry=entry, worktree=wt_path, workdir=workdir, port=svc.port)
    env["DUSK_PROJECT"] = entry.slug
    env["DUSK_SERVICE"] = svc.name
    env["DUSK_WORKTREE"] = str(wt_path)

    cmd = interpolate(svc.command, entry=entry, worktree=wt_path, workdir=workdir, port=svc.port)
    log_file = service_log_path(entry.slug, svc.name)

    # Children of a crashed run can still be alive. Starting now would overwrite the only
    # record of them, so stop them first.
    _, left = stop_managed_processes(entry.slug, svc.name, svc.stop_timeout)
    if left:
        reason = f"processes from the previous run would not stop: pids {', '.join(map(str, left))}"
        if svc.optional:
            return {"name": svc.name, "action": "skipped_optional", "reason": reason}
        raise VaultError(f"Service '{svc.name}' not started: {reason}")

    rotate_log(log_file)
    if external:
        agreed = {row["pid"]: row["started"] for row in external["processes"]}
        append_log(log_file, f"Stopping processes Dusk did not start, as agreed: {external['reason']}")
        terminate(
            lambda table: with_descendants(
                {pid for pid, started in agreed.items() if is_same_process(pid, started, table)}, table
            ),
            svc.stop_timeout,
        )
        still_there = observe(entry, svc).external
        if still_there:
            return {"name": svc.name, "action": "skipped_external", "reason": still_there["reason"]}

    append_log(log_file, f"Starting '{svc.name}' in {workdir} (worktree={wt_path}): {cmd}")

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
    record_worktree(entry.slug, svc.name, wt_path)

    launch = Launch(svc, proc, time.monotonic(), log_file, log_start)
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
    notes: list[str] = []
    if svc is None:
        if not service_processes(entry.slug, service_name, process_table()):
            raise VaultError(f"Unknown service '{service_name}'. Available: {', '.join(manifest.services)}")
        # It was removed from the manifest while it ran, and its settings went with it.
        stopped, left = stop_managed_processes(entry.slug, service_name, ServiceSpec.stop_timeout)
        if left:
            notes.append(f"Still running after SIGKILL: pids {', '.join(map(str, left))}")
            return {"name": service_name, "action": "stop_failed", "notes": notes}
        notes.append(f"Stopped pids {', '.join(map(str, stopped))}. It is no longer in {MANIFEST_REL_PATH}")
        return {"name": service_name, "action": "stopped", "notes": notes}

    if svc.stop_command:
        wt_path = saved_worktree(entry, entry.slug, svc)
        workdir = (wt_path / svc.workdir).resolve() if svc.workdir else wt_path
        stop_cmd = interpolate(
            svc.stop_command, entry=entry, worktree=wt_path, workdir=workdir, port=svc.port
        )
        log_file = service_log_path(entry.slug, svc.name)
        append_log(log_file, f"Running stop_command for '{svc.name}': {stop_cmd}")
        with log_file.open("ab") as lf:
            subprocess.run(
                ["/bin/sh", "-c", stop_cmd],
                cwd=str(workdir if workdir.is_dir() else wt_path),
                stdout=lf,
                stderr=subprocess.STDOUT,
                check=False,
            )

    stopped, left = stop_managed_processes(entry.slug, svc.name, svc.stop_timeout)
    if left:
        notes.append(f"Still running after SIGKILL: pids {', '.join(map(str, left))}")
        return {"name": svc.name, "action": "stop_failed", "notes": notes}
    observed = observe(entry, svc)
    if observed.unrecorded:
        lost = observed.unrecorded
        more, left = terminate(lambda table: with_descendants(lost & set(table), table), svc.stop_timeout)
        stopped += more
        if left:
            notes.append(f"Still running after SIGKILL: pids {', '.join(map(str, left))}")
            return {"name": svc.name, "action": "stop_failed", "notes": notes}
        observed = observe(entry, svc)
    if stopped:
        notes.append(f"Stopped pids {', '.join(map(str, stopped))}")
    if observed.external:
        notes.append(f"Left alone: {observed.external['reason']}")
        if not stopped:
            return {"name": svc.name, "action": "left_external", "notes": notes}

    return {"name": svc.name, "action": "stopped", "notes": notes}
