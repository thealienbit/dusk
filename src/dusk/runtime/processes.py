"""Finds the processes of a service and stops them. Also checks ports and health URLs."""

from __future__ import annotations

import datetime as dt
import os
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Container
from dataclasses import dataclass

from dusk.common.errors import DuskError
from dusk.runtime import records
from dusk.runtime.state import append_log, service_log_path

START_TIME_SLACK = 2.0  # seconds; ps reports process start times in whole seconds
_KILL_WAIT = 3.0  # seconds to wait for processes to disappear after SIGKILL


def port_open(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.35):
            return True
    except OSError:
        return False


def wait_port(port: int, timeout: int, label: str) -> None:
    deadline = time.monotonic() + max(1, timeout)
    while time.monotonic() < deadline:
        if port_open(port):
            return
        time.sleep(0.5)
    raise DuskError(f"{label} did not open port :{port} within {timeout}s")


def http_answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1.5):
            return True
    except urllib.error.HTTPError:
        # Any HTTP status code means the server is up and responding
        return True
    except Exception:
        return False


def read_pid(slug: str, service_name: str) -> int | None:
    """The process Dusk started for a service (the leader of its process group), if any."""
    found = records.read_pid(slug, service_name)
    return found[0] if found else None


@dataclass(frozen=True)
class Proc:
    ppid: int
    pgid: int
    started: float


def process_table() -> dict[int, Proc]:
    """Every live process on this machine. Zombies are left out: they have already exited."""
    try:
        ps = subprocess.Popen(
            ["ps", "-axo", "pid=,ppid=,pgid=,stat=,lstart="],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC"},
        )
        out, _ = ps.communicate()
    except OSError as exc:
        raise DuskError(f"Could not list processes with ps: {exc}") from exc

    table: dict[int, Proc] = {}
    for line in out.splitlines():
        parts = line.split(None, 4)
        if len(parts) != 5 or parts[3].startswith("Z"):
            continue
        try:
            started = dt.datetime.strptime(parts[4].strip(), "%a %b %d %H:%M:%S %Y")
            table[int(parts[0])] = Proc(
                ppid=int(parts[1]),
                pgid=int(parts[2]),
                started=started.replace(tzinfo=dt.timezone.utc).timestamp(),
            )
        except ValueError:
            continue
    table.pop(ps.pid, None)
    # An empty table would read as "everything has stopped", so never return one.
    if not table:
        raise DuskError("Could not list processes: ps returned nothing usable")
    return table


def service_processes(slug: str, service_name: str, table: dict[int, Proc]) -> set[int]:
    """Live processes of a service: its process group, plus descendants that left the group.

    The group outlives its leader, so this still finds children of a service that crashed.
    """
    found = records.read_pid(slug, service_name)
    if found is None:
        return set()
    leader, recorded = found
    if leader <= 1:
        return set()
    # PIDs are reused. If the leader, or the machine (PID 1), started after the PID was
    # recorded, that PID no longer refers to this service.
    for pid in (leader, 1):
        if pid in table and table[pid].started > recorded + START_TIME_SLACK:
            return set()

    found = {pid for pid, proc in table.items() if proc.pgid == leader}
    if leader in table:
        found.add(leader)
    return with_descendants(found, table)


def lost_services(slug: str, known: Container[str], table: dict[int, Proc]) -> list[str]:
    """Services Dusk started that still run, but are not in `known`, the names in the manifest.

    This happens when a service is renamed or removed from the manifest while it runs.
    """
    names = records.services_with_pids(slug)
    return [name for name in names if name not in known and service_processes(slug, name, table)]


def running_services(slug: str) -> list[str]:
    """Services Dusk started for a project whose processes are still running."""
    table = process_table()
    return [name for name in records.services_with_pids(slug) if service_processes(slug, name, table)]


def with_descendants(pids: set[int], table: dict[int, Proc]) -> set[int]:
    children: dict[int, list[int]] = {}
    for pid, proc in table.items():
        children.setdefault(proc.ppid, []).append(pid)
    found = set(pids)
    queue = list(pids)
    while queue:
        for child in children.get(queue.pop(), []):
            if child not in found:
                found.add(child)
                queue.append(child)
    return found


def _signal_pid(pid: int, sig: int) -> None:
    try:
        os.kill(pid, sig)
    except OSError:
        pass


def terminate(
    find: Callable[[dict[int, Proc]], set[int]], timeout: int, *, group: int | None = None
) -> tuple[list[int], list[int]]:
    """Stop the processes that `find` picks from a process table. Returns (found, still running) PIDs.

    Each process gets one SIGTERM, because many programs treat a second one as "quit now".
    Whatever is left after `timeout` seconds gets SIGKILL. Members of `group` are signalled with
    one call for the whole group.
    """
    table = process_table()
    first = find(table)
    if not first:
        return [], []
    tracked = {pid: table[pid].started for pid in first}

    def remaining() -> set[int]:
        now = process_table()
        for pid in find(now):
            tracked.setdefault(pid, now[pid].started)
        alive = {pid for pid, started in tracked.items() if is_same_process(pid, started, now)}
        # Dusk's own UI can run as a Dusk service. It is signalled like the rest, but it cannot
        # wait for itself to exit.
        return alive - {os.getpid()}

    def wait_until_gone(seconds: float) -> set[int]:
        deadline = time.monotonic() + seconds
        left = remaining()
        while left and time.monotonic() < deadline:
            time.sleep(0.25)
            left = remaining()
        return left

    if group is not None and any(table[pid].pgid == group for pid in first):
        try:
            os.killpg(group, signal.SIGTERM)
        except OSError:
            pass
    for pid in first:
        if group is None or table[pid].pgid != group:
            _signal_pid(pid, signal.SIGTERM)

    left = wait_until_gone(max(1, timeout))
    if left:
        for pid in left:
            _signal_pid(pid, signal.SIGKILL)
        left = wait_until_gone(_KILL_WAIT)
    return sorted(first), sorted(left)


def is_same_process(pid: int, started: float, table: dict[int, Proc]) -> bool:
    return pid in table and abs(table[pid].started - started) <= START_TIME_SLACK


def stop_managed_processes(slug: str, service_name: str, timeout: int) -> tuple[list[int], list[int]]:
    """Stop everything Dusk recorded for a service. Returns (found, still running) PIDs.

    The recorded PID is cleared only once everything is gone, so a failed stop can be retried.
    """
    stopped, left = terminate(
        lambda table: service_processes(slug, service_name, table),
        timeout,
        group=read_pid(slug, service_name),
    )
    if stopped:
        append_log(
            service_log_path(slug, service_name),
            f"Stopped '{service_name}' (pids {', '.join(map(str, stopped))})",
        )
    if not left:
        records.clear_pid(slug, service_name)
    return stopped, left
