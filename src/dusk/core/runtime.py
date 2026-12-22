"""Declarative local runtime orchestrator with shared envs and per-service worktree switching.

Manifest (shareable, zero secrets):
    <vault>/_meta/runtime.yaml

Local state & secrets (never committed to git, survives deleting any worktree):
    <DUSK_HOME>/runtime/<project>/
        env/        shared .env files (chmod 0600)
        venvs/      optional shared virtualenvs
        logs/       <service>.log, infra.log
        pids/       <service>.pid
        state.json  active worktree path per service
        runtime.lock  held while a command changes the runtime
"""

from __future__ import annotations

import datetime as dt
import fcntl
import functools
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from dusk.constants import get_home
from dusk.core.vault import VaultError
from dusk.core.worktrees import list_repo_worktrees
from dusk.registry import ProjectEntry


MANIFEST_REL_PATH = "_meta/runtime.yaml"
_SHELL_BOUNDARY_RE = re.compile(r"^(-?(zsh|bash|fish|sh)( |$)|tmux|login|/sbin/launchd)")
_START_TIME_SLACK = 2.0  # seconds; ps reports process start times in whole seconds
_KILL_WAIT = 3.0  # seconds to wait for processes to disappear after SIGKILL
_VAR_TOKEN_RE = re.compile(r"\$\{(ENV|VENV|REPO|WORKTREE|WORKDIR|PORT)(?::([^}]+))?\}")


@dataclass(frozen=True)
class SharedEnvSpec:
    name: str
    template: str | None = None
    source: str | None = None
    description: str = ""


@dataclass(frozen=True)
class SharedVenvSpec:
    name: str
    python: str | None = None
    description: str = ""


@dataclass(frozen=True)
class InfraSpec:
    name: str
    start: str
    stop: str | None = None
    port: int | None = None
    source: str | None = None
    workdir: str = ""
    timeout: int = 120
    optional: bool = False


@dataclass(frozen=True)
class ServiceSpec:
    name: str
    source: str
    command: str
    workdir: str = ""
    port: int | None = None
    health_url: str | None = None
    stop_command: str | None = None
    process_pattern: str | None = None
    links: dict[str, str] = field(default_factory=dict)
    env_file: str | None = None
    env: dict[str, str] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    switch_group: str | None = None
    stop_timeout: int = 10
    start_timeout: int = 60
    optional: bool = False


@dataclass(frozen=True)
class RuntimeManifest:
    version: int
    path: Path
    shared_envs: dict[str, SharedEnvSpec] = field(default_factory=dict)
    shared_venvs: dict[str, SharedVenvSpec] = field(default_factory=dict)
    infra: dict[str, InfraSpec] = field(default_factory=dict)
    services: dict[str, ServiceSpec] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "path": str(self.path),
            "shared": {
                "envs": {
                    k: {
                        "name": v.name,
                        "template": v.template,
                        "source": v.source,
                        "description": v.description,
                    }
                    for k, v in self.shared_envs.items()
                },
                "venvs": {
                    k: {"name": v.name, "python": v.python, "description": v.description}
                    for k, v in self.shared_venvs.items()
                },
            },
            "infra": {
                k: {
                    "name": v.name,
                    "port": v.port,
                    "source": v.source,
                    "workdir": v.workdir,
                    "start": v.start,
                    "stop": v.stop,
                    "timeout": v.timeout,
                    "optional": v.optional,
                }
                for k, v in self.infra.items()
            },
            "services": {
                k: {
                    "name": v.name,
                    "source": v.source,
                    "workdir": v.workdir,
                    "command": v.command,
                    "stop_command": v.stop_command,
                    "port": v.port,
                    "health_url": v.health_url,
                    "process_pattern": v.process_pattern,
                    "links": dict(v.links),
                    "env_file": v.env_file,
                    "env": dict(v.env),
                    "depends_on": list(v.depends_on),
                    "switch_group": v.switch_group,
                    "stop_timeout": v.stop_timeout,
                    "start_timeout": v.start_timeout,
                    "optional": v.optional,
                }
                for k, v in self.services.items()
            },
        }


# ---------------------------------------------------------------------------
# Paths & state
# ---------------------------------------------------------------------------

def manifest_path(vault_path: Path) -> Path:
    return vault_path / MANIFEST_REL_PATH


def runtime_root(slug: str) -> Path:
    root = get_home() / "runtime" / slug
    for sub in ("env", "venvs", "logs", "pids"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def _state_path(slug: str) -> Path:
    return runtime_root(slug) / "state.json"


def _load_state(slug: str) -> dict[str, Any]:
    path = _state_path(slug)
    if not path.is_file():
        return {"worktrees": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("worktrees", {})
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"worktrees": {}}


def _save_state(slug: str, state: dict[str, Any]) -> None:
    path = _state_path(slug)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


@contextmanager
def _runtime_lock(slug: str, command: str) -> Iterator[None]:
    """Let one command at a time change a project's runtime; refuse a second one straight away.

    The operating system drops the lock when its holder exits, so a crash cannot leave it stuck.
    The file itself stays: deleting it would let two commands lock two different files.
    """
    with (runtime_root(slug) / "runtime.lock").open("a+", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.seek(0)
            holder = lock.read().strip()
            detail = f": {holder}" if holder else ""
            raise VaultError(f"Another runtime command is running for '{slug}'{detail}") from None
        lock.truncate(0)
        lock.write(f"{command} (pid {os.getpid()}, started {dt.datetime.now():%H:%M})")
        lock.flush()
        try:
            yield
        finally:
            lock.truncate(0)


def _exclusive(command: str) -> Callable[[Callable[..., dict[str, Any]]], Callable[..., dict[str, Any]]]:
    """Run a function that takes a project entry first while holding that project's runtime lock."""

    def decorate(func: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
        @functools.wraps(func)
        def locked(entry: ProjectEntry, *args: Any, **kwargs: Any) -> dict[str, Any]:
            with _runtime_lock(entry.slug, command):
                return func(entry, *args, **kwargs)

        return locked

    return decorate


def _safe_name(name: str, kind: str) -> str:
    cleaned = name.strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or cleaned in (".", ".."):
        raise VaultError(f"Invalid {kind} name: {name!r}")
    return cleaned


def shared_env_path(slug: str, env_name: str) -> Path:
    return runtime_root(slug) / "env" / _safe_name(env_name, "shared env")


def shared_venv_path(slug: str, venv_name: str) -> Path:
    return runtime_root(slug) / "venvs" / _safe_name(venv_name, "shared venv")


def service_log_path(slug: str, service_name: str) -> Path:
    return runtime_root(slug) / "logs" / f"{_safe_name(service_name, 'log')}.log"


def service_pid_path(slug: str, service_name: str) -> Path:
    return runtime_root(slug) / "pids" / f"{_safe_name(service_name, 'pid')}.pid"


# ---------------------------------------------------------------------------
# Manifest parsing & validation
# ---------------------------------------------------------------------------

def _as_optional_int(val: Any, field_name: str) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError) as exc:
        raise VaultError(f"Manifest field '{field_name}' must be an integer, got {val!r}") from exc


def load_manifest(vault_path: Path) -> RuntimeManifest | None:
    """Load and parse <vault>/_meta/runtime.yaml, or return None if absent."""
    path = manifest_path(vault_path)
    if not path.is_file():
        return None
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise VaultError(f"Failed to parse {MANIFEST_REL_PATH}: {exc}") from exc

    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise VaultError(f"{MANIFEST_REL_PATH} must contain a YAML mapping at top level")

    version = _as_optional_int(raw.get("version", 1), "version") or 1

    shared_raw = raw.get("shared") or {}
    if not isinstance(shared_raw, dict):
        raise VaultError("'shared' in runtime.yaml must be a mapping")

    shared_envs: dict[str, SharedEnvSpec] = {}
    for name, cfg in (shared_raw.get("envs") or {}).items():
        safe = _safe_name(str(name), "shared env")
        if cfg is None:
            cfg = {}
        elif isinstance(cfg, str):
            cfg = {"template": cfg}
        elif not isinstance(cfg, dict):
            raise VaultError(f"shared.envs.{safe} must be a mapping or template string")
        shared_envs[safe] = SharedEnvSpec(
            name=safe,
            template=str(cfg["template"]).strip() if cfg.get("template") else None,
            source=str(cfg["source"]).strip() if cfg.get("source") else None,
            description=str(cfg.get("description") or ""),
        )

    shared_venvs: dict[str, SharedVenvSpec] = {}
    for name, cfg in (shared_raw.get("venvs") or {}).items():
        safe = _safe_name(str(name), "shared venv")
        if cfg is None:
            cfg = {}
        elif not isinstance(cfg, dict):
            raise VaultError(f"shared.venvs.{safe} must be a mapping")
        shared_venvs[safe] = SharedVenvSpec(
            name=safe,
            python=str(cfg["python"]).strip() if cfg.get("python") else None,
            description=str(cfg.get("description") or ""),
        )

    infra: dict[str, InfraSpec] = {}
    for name, cfg in (raw.get("infra") or {}).items():
        safe = _safe_name(str(name), "infra")
        if not isinstance(cfg, dict) or not cfg.get("start"):
            raise VaultError(f"infra.{safe} must be a mapping with a 'start' command")
        infra[safe] = InfraSpec(
            name=safe,
            start=str(cfg["start"]),
            stop=str(cfg["stop"]) if cfg.get("stop") else None,
            port=_as_optional_int(cfg.get("port"), f"infra.{safe}.port"),
            source=str(cfg["source"]).strip() if cfg.get("source") else None,
            workdir=str(cfg.get("workdir") or ""),
            timeout=_as_optional_int(cfg.get("timeout", 120), f"infra.{safe}.timeout") or 120,
            optional=bool(cfg.get("optional", False)),
        )

    services: dict[str, ServiceSpec] = {}
    for name, cfg in (raw.get("services") or {}).items():
        safe = _safe_name(str(name), "service")
        if not isinstance(cfg, dict):
            raise VaultError(f"services.{safe} must be a mapping")
        source = str(cfg.get("source") or "").strip()
        command = str(cfg.get("command") or "").strip()
        if not source or not command:
            raise VaultError(f"services.{safe} requires both 'source' and 'command'")
        raw_links = cfg.get("links") or {}
        if not isinstance(raw_links, dict):
            raise VaultError(f"services.{safe}.links must be a mapping of dest -> env:<name>|venv:<name>")
        raw_env = cfg.get("env") or {}
        if not isinstance(raw_env, dict):
            raise VaultError(f"services.{safe}.env must be a mapping")
        deps = cfg.get("depends_on") or []
        if isinstance(deps, str):
            deps = [deps]
        services[safe] = ServiceSpec(
            name=safe,
            source=source,
            command=command,
            workdir=str(cfg.get("workdir") or ""),
            port=_as_optional_int(cfg.get("port"), f"services.{safe}.port"),
            health_url=str(cfg["health_url"]).strip() if cfg.get("health_url") else None,
            stop_command=str(cfg["stop_command"]).strip() if cfg.get("stop_command") else None,
            process_pattern=str(cfg["process_pattern"]).strip() if cfg.get("process_pattern") else None,
            links={str(k): str(v) for k, v in raw_links.items()},
            env_file=str(cfg["env_file"]).strip() if cfg.get("env_file") else None,
            env={str(k): str(v) for k, v in raw_env.items()},
            depends_on=[str(d) for d in deps],
            switch_group=str(cfg["switch_group"]).strip() if cfg.get("switch_group") else None,
            stop_timeout=_as_optional_int(cfg.get("stop_timeout", 10), f"services.{safe}.stop_timeout") or 10,
            start_timeout=_as_optional_int(cfg.get("start_timeout", 60), f"services.{safe}.start_timeout") or 60,
            optional=bool(cfg.get("optional", False)),
        )

    return RuntimeManifest(
        version=version,
        path=path,
        shared_envs=shared_envs,
        shared_venvs=shared_venvs,
        infra=infra,
        services=services,
    )


def validate_manifest(entry: ProjectEntry, manifest: RuntimeManifest) -> list[str]:
    """Validate manifest references against registered project sources. Returns error strings."""
    errors: list[str] = []
    sources = entry.source_configs

    for inf in manifest.infra.values():
        if inf.source and inf.source not in sources:
            errors.append(f"infra.{inf.name}: source '{inf.source}' is not linked to project '{entry.slug}'")

    for svc in manifest.services.values():
        if svc.source not in sources:
            errors.append(f"services.{svc.name}: source '{svc.source}' is not linked to project '{entry.slug}'")
        for dest, target in svc.links.items():
            if not (target.startswith("env:") or target.startswith("venv:")):
                errors.append(
                    f"services.{svc.name}.links[{dest!r}]: target must start with 'env:' or 'venv:' (got {target!r})"
                )
        for dep in svc.depends_on:
            if dep not in manifest.infra and dep not in manifest.services:
                errors.append(f"services.{svc.name}: depends_on unknown target '{dep}'")
    return errors


# ---------------------------------------------------------------------------
# Low-level network, process, and symlink helpers
# ---------------------------------------------------------------------------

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
    raise VaultError(f"{label} did not open port :{port} within {timeout}s")


def wait_http(url: str, timeout: int, label: str, pid: int | None = None) -> None:
    deadline = time.monotonic() + max(1, timeout)
    while time.monotonic() < deadline:
        if pid is not None and not _pid_alive(pid):
            raise VaultError(f"{label} exited while starting (check logs for details)")
        try:
            with urllib.request.urlopen(url, timeout=1.5):
                return
        except urllib.error.HTTPError:
            # Any HTTP status code means the server is up and responding
            return
        except Exception:
            time.sleep(0.6)
    raise VaultError(f"{label} did not respond at {url} within {timeout}s")


def _pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _read_pid(slug: str, service_name: str) -> int | None:
    path = service_pid_path(slug, service_name)
    if not path.is_file():
        return None
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _is_managed_running(slug: str, service_name: str) -> bool:
    return _pid_alive(_read_pid(slug, service_name))


def _child_pids(pid: int) -> list[int]:
    proc = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return []
    out: list[int] = []
    for line in proc.stdout.splitlines():
        try:
            out.append(int(line.strip()))
        except ValueError:
            pass
    return out


def _kill_tree(pid: int, sig: int = signal.SIGTERM) -> None:
    for child in _child_pids(pid):
        _kill_tree(child, sig)
    try:
        os.kill(pid, sig)
    except OSError:
        pass


@dataclass(frozen=True)
class _Proc:
    ppid: int
    pgid: int
    started: float


def _process_table() -> dict[int, _Proc]:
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
        raise VaultError(f"Could not list processes with ps: {exc}") from exc

    table: dict[int, _Proc] = {}
    for line in out.splitlines():
        parts = line.split(None, 4)
        if len(parts) != 5 or parts[3].startswith("Z"):
            continue
        try:
            started = dt.datetime.strptime(parts[4].strip(), "%a %b %d %H:%M:%S %Y")
            table[int(parts[0])] = _Proc(
                ppid=int(parts[1]),
                pgid=int(parts[2]),
                started=started.replace(tzinfo=dt.timezone.utc).timestamp(),
            )
        except ValueError:
            continue
    table.pop(ps.pid, None)
    # An empty table would read as "everything has stopped", so never return one.
    if not table:
        raise VaultError("Could not list processes: ps returned nothing usable")
    return table


def _service_processes(slug: str, service_name: str, table: dict[int, _Proc]) -> set[int]:
    """Live processes of a service: its process group, plus descendants that left the group.

    The group outlives its leader, so this still finds children of a service that crashed.
    """
    leader = _read_pid(slug, service_name)
    if leader is None or leader <= 1:
        return set()
    try:
        recorded = service_pid_path(slug, service_name).stat().st_mtime
    except OSError:
        return set()
    # PIDs are reused. If the leader, or the machine (PID 1), started after the PID was
    # recorded, that PID no longer refers to this service.
    for pid in (leader, 1):
        if pid in table and table[pid].started > recorded + _START_TIME_SLACK:
            return set()

    children: dict[int, list[int]] = {}
    for pid, proc in table.items():
        children.setdefault(proc.ppid, []).append(pid)
    found = {pid for pid, proc in table.items() if proc.pgid == leader}
    if leader in table:
        found.add(leader)
    queue = list(found)
    while queue:
        for child in children.get(queue.pop(), []):
            if child not in found:
                found.add(child)
                queue.append(child)
    # Dusk's own UI can run as a Dusk service. It must not wait for itself to exit.
    found.discard(os.getpid())
    return found


def _signal_pid(pid: int, sig: int) -> None:
    try:
        os.kill(pid, sig)
    except OSError:
        pass


def _stop_managed_processes(slug: str, service_name: str, timeout: int) -> tuple[list[int], list[int]]:
    """Stop everything Dusk started for a service. Returns (found, still running) PIDs.

    Each process gets one SIGTERM, because many programs treat a second one as "quit now".
    Whatever is left after `timeout` seconds gets SIGKILL. The PID file is removed only once
    everything is gone, so a failed stop can be retried.
    """
    table = _process_table()
    first = _service_processes(slug, service_name, table)
    pid_file = service_pid_path(slug, service_name)
    if not first:
        pid_file.unlink(missing_ok=True)
        return [], []

    leader = _read_pid(slug, service_name)
    tracked = {pid: table[pid].started for pid in first}
    _append_log(
        service_log_path(slug, service_name),
        f"Stopping '{service_name}' (pids {', '.join(map(str, sorted(first)))})",
    )

    def remaining() -> set[int]:
        now = _process_table()
        for pid in _service_processes(slug, service_name, now):
            tracked.setdefault(pid, now[pid].started)
        return {
            pid
            for pid, started in tracked.items()
            if pid in now and abs(now[pid].started - started) <= _START_TIME_SLACK
        }

    def wait_until_gone(seconds: float) -> set[int]:
        deadline = time.monotonic() + seconds
        left = remaining()
        while left and time.monotonic() < deadline:
            time.sleep(0.25)
            left = remaining()
        return left

    # One call signals the whole group, so only processes outside it are signalled one by one.
    if leader is not None and any(table[pid].pgid == leader for pid in first):
        try:
            os.killpg(leader, signal.SIGTERM)
        except OSError:
            pass
    for pid in first:
        if table[pid].pgid != leader:
            _signal_pid(pid, signal.SIGTERM)

    left = wait_until_gone(max(1, timeout))
    if left:
        for pid in left:
            _signal_pid(pid, signal.SIGKILL)
        left = wait_until_gone(_KILL_WAIT)
    if not left:
        pid_file.unlink(missing_ok=True)
    return sorted(first), sorted(left)


def _matching_root(pid: int, pattern: str) -> int | None:
    """Walk process ancestry up to (never past) shell/tmux/launchd to find highest matching command."""
    try:
        regex = re.compile(pattern)
    except re.error:
        return None
    cur = pid
    found: int | None = None
    for _ in range(6):
        if cur <= 1:
            break
        cmd_p = subprocess.run(["ps", "-o", "command=", "-p", str(cur)], capture_output=True, text=True, check=False)
        cmd = cmd_p.stdout.strip()
        if not cmd or _SHELL_BOUNDARY_RE.search(cmd):
            break
        if regex.search(cmd):
            found = cur
        ppid_p = subprocess.run(["ps", "-o", "ppid=", "-p", str(cur)], capture_output=True, text=True, check=False)
        try:
            cur = int(ppid_p.stdout.strip())
        except ValueError:
            break
    return found


def _stop_port_if_matches(port: int, pattern: str | None) -> list[str]:
    notes: list[str] = []
    if not pattern or not shutil.which("lsof"):
        return notes
    proc = subprocess.run(
        ["lsof", f"-tiTCP:{port}", "-sTCP:LISTEN"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return notes
    killed = False
    for raw in proc.stdout.splitlines():
        try:
            pid = int(raw.strip())
        except ValueError:
            continue
        if not _pid_alive(pid):
            continue
        root = _matching_root(pid, pattern)
        if root is not None:
            _kill_tree(root, signal.SIGTERM)
            killed = True
            notes.append(f"Stopped external process pid {root} on :{port}")
        else:
            notes.append(f"Port :{port} held by unrelated pid {pid} — left alone")
    if killed:
        deadline = time.monotonic() + 8.0
        while port_open(port) and time.monotonic() < deadline:
            time.sleep(0.3)
    return notes


def _external_proc_matches(pattern: str | None) -> bool:
    if not pattern or not shutil.which("pgrep"):
        return False
    proc = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True, check=False)
    return proc.returncode == 0 and bool(proc.stdout.strip())


def _resolve_worktree(entry: ProjectEntry, source_name: str, arg: str | None = None) -> Path:
    spec = entry.source_configs.get(source_name)
    if spec is None or not spec.path.is_dir():
        raise VaultError(f"Source repository '{source_name}' is not linked or missing on disk")
    root = spec.path.resolve()
    if not arg:
        return root

    worktrees = list_repo_worktrees(root)
    candidate = Path(arg).expanduser()
    if candidate.is_dir():
        resolved = candidate.resolve()
        if any(Path(w["path"]).resolve() == resolved for w in worktrees):
            return resolved
        raise VaultError(f"'{arg}' is not a registered git worktree of '{source_name}'")

    key = arg.strip()
    for wt in worktrees:
        wt_path = Path(wt["path"]).resolve()
        if (
            wt.get("branch") == key
            or wt.get("name") == key
            or wt_path.name == key
            or str(wt_path) == key
        ):
            return wt_path
    available = ", ".join(
        f"{w.get('branch') or w.get('name')} ({w.get('name')})" for w in worktrees
    )
    raise VaultError(f"No worktree of '{source_name}' matches '{arg}'. Available: {available}")


def _saved_worktree(entry: ProjectEntry, slug: str, service: ServiceSpec) -> Path:
    state = _load_state(slug)
    saved = (state.get("worktrees") or {}).get(service.name)
    if saved and Path(saved).is_dir():
        try:
            return _resolve_worktree(entry, service.source, saved)
        except VaultError:
            pass
    return _resolve_worktree(entry, service.source, None)


def _record_worktree(slug: str, service_name: str, wt_path: Path) -> None:
    state = _load_state(slug)
    state.setdefault("worktrees", {})[service_name] = str(wt_path.resolve())
    _save_state(slug, state)


def _link_target_path(slug: str, target_spec: str) -> Path:
    if target_spec.startswith("env:"):
        return shared_env_path(slug, target_spec[4:])
    if target_spec.startswith("venv:"):
        return shared_venv_path(slug, target_spec[5:])
    raise VaultError(f"Unsupported shared link target: {target_spec!r}")


def ensure_service_links(slug: str, service: ServiceSpec, worktree_path: Path) -> list[str]:
    """Safely symlink shared env/venv files into a worktree. Never overwrites real files/dirs."""
    created: list[str] = []
    wt_root = worktree_path.resolve()
    for rel_dest, target_spec in service.links.items():
        target = _link_target_path(slug, target_spec)
        if not target.exists():
            kind = "shared env file" if target_spec.startswith("env:") else "shared venv"
            raise VaultError(
                f"Missing {kind} '{target}' required by service '{service.name}'. "
                f"Create it first (e.g. `dusk run env init` or populate {target})."
            )
        dest = (wt_root / rel_dest).resolve() if not (wt_root / rel_dest).is_symlink() else (wt_root / rel_dest)
        # Ensure destination stays inside worktree
        if not dest.parent.resolve().is_relative_to(wt_root) and dest.parent.resolve() != wt_root:
            raise VaultError(f"Link destination '{rel_dest}' escapes worktree root")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink():
            cur = Path(os.readlink(dest))
            if cur == target:
                continue
            raise VaultError(
                f"{dest} currently symlinks to {cur}, expected {target}. "
                f"Fix with: ln -sfn {shlex.quote(str(target))} {shlex.quote(str(dest))}"
            )
        if dest.exists():
            today = dt.date.today().isoformat()
            raise VaultError(
                f"{dest} is a real file/dir, not a symlink to shared {target_spec}. "
                f"Move it aside first: mv {shlex.quote(str(dest))} {shlex.quote(str(dest))}.bak-{today}"
            )
        os.symlink(target, dest)
        created.append(f"{rel_dest} -> {target}")
    return created


def _parse_env_file(path: Path) -> dict[str, str]:
    parsed: dict[str, str] = {}
    if not path.is_file():
        return parsed
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key:
            parsed[key] = val
    return parsed


def _interpolate(
    text: str,
    *,
    entry: ProjectEntry,
    worktree: Path,
    workdir: Path,
    port: int | None,
) -> str:
    def repl(match: re.Match[str]) -> str:
        kind = match.group(1)
        arg = (match.group(2) or "").strip()
        if kind == "ENV":
            return str(shared_env_path(entry.slug, arg))
        if kind == "VENV":
            return str(shared_venv_path(entry.slug, arg))
        if kind == "REPO":
            spec = entry.source_configs.get(arg)
            if spec is None:
                raise VaultError(f"Unknown repo placeholder '${{REPO:{arg}}}'")
            return str(spec.path.resolve())
        if kind == "WORKTREE":
            return str(worktree)
        if kind == "WORKDIR":
            return str(workdir)
        if kind == "PORT":
            return str(port or "")
        return match.group(0)

    return _VAR_TOKEN_RE.sub(repl, text)


def _append_log(path: Path, line: str) -> None:
    ts = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"[dusk {ts}] {line}\n")


def _worktree_git_info(wt_path: Path) -> tuple[str | None, int]:
    branch_p = subprocess.run(
        ["git", "-C", str(wt_path), "rev-parse", "--abbrev-ref", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    branch = branch_p.stdout.strip() if branch_p.returncode == 0 else None
    dirty_p = subprocess.run(
        ["git", "-C", str(wt_path), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
    )
    dirty = len([l for l in dirty_p.stdout.splitlines() if l.strip()]) if dirty_p.returncode == 0 else 0
    return branch, dirty


# ---------------------------------------------------------------------------
# Public Runtime Operations (CLI + Localhost UI)
# ---------------------------------------------------------------------------

def list_shared_envs(entry: ProjectEntry) -> list[dict[str, Any]]:
    """List declared and existing shared .env files for a project."""
    manifest = load_manifest(entry.vault_path)
    env_dir = runtime_root(entry.slug) / "env"
    names: list[str] = []
    specs = manifest.shared_envs if manifest else {}
    for n in specs:
        names.append(n)
    for p in sorted(env_dir.iterdir()):
        if p.is_file() and p.name not in names:
            names.append(p.name)

    results: list[dict[str, Any]] = []
    for name in names:
        spec = specs.get(name)
        path = shared_env_path(entry.slug, name)
        exists = path.is_file()
        key_count = len(_parse_env_file(path)) if exists else 0
        results.append(
            {
                "name": name,
                "path": str(path),
                "exists": exists,
                "key_count": key_count,
                "template": spec.template if spec else None,
                "source": spec.source if spec else None,
                "description": spec.description if spec else "",
            }
        )
    return results


def init_shared_envs(entry: ProjectEntry) -> list[dict[str, Any]]:
    """Create missing shared .env files (copying from declared template if present) with chmod 600."""
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        raise VaultError(f"No {MANIFEST_REL_PATH} found in project '{entry.slug}'")

    results: list[dict[str, Any]] = []
    for name, spec in manifest.shared_envs.items():
        dest = shared_env_path(entry.slug, name)
        if dest.is_file():
            results.append({"name": name, "path": str(dest), "status": "exists"})
            continue
        template_content = f"# Shared Dusk runtime env for {entry.slug} ({name})\n# Fill in your local secrets below (never committed to git).\n"
        copied_from: str | None = None
        if spec.template:
            tpl_candidates: list[Path] = []
            if spec.source and spec.source in entry.source_configs:
                tpl_candidates.append(entry.source_configs[spec.source].path / spec.template)
            for src in entry.source_configs.values():
                tpl_candidates.append(src.path / spec.template)
            for cand in tpl_candidates:
                if cand.is_file():
                    template_content = cand.read_text(encoding="utf-8")
                    copied_from = str(cand)
                    break
        dest.write_text(template_content, encoding="utf-8")
        try:
            os.chmod(dest, 0o600)
        except OSError:
            pass
        results.append(
            {
                "name": name,
                "path": str(dest),
                "status": "created",
                "copied_from": copied_from,
            }
        )
    return results


def read_shared_env_text(entry: ProjectEntry, env_name: str) -> dict[str, Any]:
    path = shared_env_path(entry.slug, env_name)
    return {
        "name": env_name,
        "path": str(path),
        "exists": path.is_file(),
        "content": path.read_text(encoding="utf-8") if path.is_file() else "",
    }


def write_shared_env_text(entry: ProjectEntry, env_name: str, content: str) -> dict[str, Any]:
    path = shared_env_path(entry.slug, env_name)
    path.write_text(content, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return {
        "name": env_name,
        "path": str(path),
        "saved": True,
        "key_count": len(_parse_env_file(path)),
    }


def _service_state(entry: ProjectEntry, svc: ServiceSpec) -> tuple[str, int | None]:
    pid = _read_pid(entry.slug, svc.name)
    if _pid_alive(pid):
        return "up", pid
    if svc.port and port_open(svc.port):
        return "external", None
    if not svc.port and _external_proc_matches(svc.process_pattern):
        return "external", None
    return "DOWN", None


def active_runtime_worktrees(entry: ProjectEntry) -> dict[str, str]:
    """Return {repo_name: resolved_worktree_path} for repos with a currently running runtime service."""
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        return {}
    managed_active: dict[str, str] = {}
    external_active: dict[str, str] = {}
    for svc in manifest.services.values():
        if svc.source not in entry.source_configs:
            continue
        if not entry.source_configs[svc.source].path.is_dir():
            continue
        state, _ = _service_state(entry, svc)
        if state == "up" and svc.source not in managed_active:
            wt = _saved_worktree(entry, entry.slug, svc)
            managed_active[svc.source] = str(wt.resolve())
        elif state == "external" and svc.source not in external_active:
            wt = _saved_worktree(entry, entry.slug, svc)
            external_active[svc.source] = str(wt.resolve())
    merged = dict(external_active)
    merged.update(managed_active)
    return merged


def runtime_status(entry: ProjectEntry) -> dict[str, Any]:
    """Full live status of infra, services, worktrees, shared envs, and group warnings."""
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        return {
            "project": entry.slug,
            "configured": False,
            "manifest_path": str(manifest_path(entry.vault_path)),
            "runtime_dir": str(runtime_root(entry.slug)),
            "errors": [],
            "warnings": [],
            "infra": [],
            "services": [],
            "shared_envs": list_shared_envs(entry),
        }

    errors = validate_manifest(entry, manifest)
    warnings: list[str] = []

    infra_rows: list[dict[str, Any]] = []
    for inf in manifest.infra.values():
        is_up = port_open(inf.port) if inf.port else False
        infra_rows.append(
            {
                "name": inf.name,
                "port": inf.port,
                "state": "up" if is_up else ("unknown" if inf.port is None else "DOWN"),
                "optional": inf.optional,
            }
        )

    service_rows: list[dict[str, Any]] = []
    group_worktrees: dict[str, set[str]] = {}
    for svc in manifest.services.values():
        state, pid = _service_state(entry, svc)
        wt_path: Path | None = None
        branch: str | None = None
        dirty = 0
        if svc.source in entry.source_configs and entry.source_configs[svc.source].path.is_dir():
            wt_path = _saved_worktree(entry, entry.slug, svc)
            branch, dirty = _worktree_git_info(wt_path)
            if svc.switch_group and state == "up":
                group_worktrees.setdefault(svc.switch_group, set()).add(str(wt_path))
        log_file = service_log_path(entry.slug, svc.name)
        service_rows.append(
            {
                "name": svc.name,
                "source": svc.source,
                "workdir": svc.workdir,
                "port": svc.port,
                "health_url": svc.health_url,
                "state": state,
                "pid": pid,
                "worktree": str(wt_path) if wt_path else None,
                "worktree_name": wt_path.name if wt_path else None,
                "branch": branch,
                "uncommitted": dirty,
                "switch_group": svc.switch_group,
                "optional": svc.optional,
                "log_path": str(log_file),
                "has_log": log_file.is_file() and log_file.stat().st_size > 0,
                "links": dict(svc.links),
                "env_file": svc.env_file,
            }
        )

    for grp, wts in group_worktrees.items():
        if len(wts) > 1:
            warnings.append(
                f"Services in switch_group '{grp}' are running from different worktrees: {', '.join(sorted(wts))}"
            )

    envs = list_shared_envs(entry)
    missing_envs = [e["name"] for e in envs if not e["exists"]]
    if missing_envs:
        warnings.append(
            f"Missing shared env file(s): {', '.join(missing_envs)} (run `dusk run env init` and populate secrets)"
        )

    return {
        "project": entry.slug,
        "configured": True,
        "manifest_path": str(manifest.path),
        "runtime_dir": str(runtime_root(entry.slug)),
        "errors": errors,
        "warnings": warnings,
        "infra": infra_rows,
        "services": service_rows,
        "shared_envs": envs,
    }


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


def start_service(
    entry: ProjectEntry,
    manifest: RuntimeManifest,
    service_name: str,
    *,
    worktree_arg: str | None = None,
    skip_if_external: bool = True,
) -> dict[str, Any]:
    svc = manifest.services.get(service_name)
    if svc is None:
        raise VaultError(f"Unknown service '{service_name}'. Available: {', '.join(manifest.services)}")

    state, cur_pid = _service_state(entry, svc)
    if state == "up":
        return {"name": svc.name, "action": "already_running", "pid": cur_pid}
    if state == "external" and skip_if_external:
        return {
            "name": svc.name,
            "action": "skipped_external",
            "reason": f"already running outside dusk (stop it or run `dusk run restart {svc.name}`)",
        }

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

    _append_log(log_file, f"Starting '{svc.name}' in {workdir} (worktree={wt_path}): {cmd}")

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

    if svc.health_url:
        try:
            wait_http(svc.health_url, svc.start_timeout, svc.name, pid=proc.pid)
        except VaultError:
            if not svc.optional:
                raise
            return {"name": svc.name, "action": "failed_optional", "pid": proc.pid}
    elif svc.port:
        try:
            wait_port(svc.port, svc.start_timeout, svc.name)
        except VaultError:
            if not svc.optional:
                raise
            return {"name": svc.name, "action": "failed_optional", "pid": proc.pid}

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
    if stopped:
        notes.append(f"Stopped managed pids {', '.join(map(str, stopped))}")

    if svc.port and port_open(svc.port):
        notes.extend(_stop_port_if_matches(svc.port, svc.process_pattern))

    return {"name": svc.name, "action": "stopped", "notes": notes}


@_exclusive("up")
def runtime_up(
    entry: ProjectEntry,
    *,
    services: list[str] | None = None,
    worktree_overrides: dict[str, str] | None = None,
    start_infra: bool = True,
) -> dict[str, Any]:
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        raise VaultError(f"No {MANIFEST_REL_PATH} found in project '{entry.slug}'")
    errors = validate_manifest(entry, manifest)
    if errors:
        raise VaultError("Invalid runtime manifest:\n- " + "\n- ".join(errors))

    infra_results: list[dict[str, Any]] = []
    if start_infra:
        for inf in manifest.infra.values():
            infra_results.append(_start_infra_one(entry, inf))

    targets = services or list(manifest.services.keys())
    overrides = worktree_overrides or {}
    service_results: list[dict[str, Any]] = []
    for name in targets:
        svc = manifest.services.get(name)
        if svc is None:
            raise VaultError(f"Unknown service '{name}'")
        wt_override = overrides.get(name) or overrides.get(svc.source)
        service_results.append(
            start_service(entry, manifest, name, worktree_arg=wt_override, skip_if_external=True)
        )

    return {
        "project": entry.slug,
        "infra": infra_results,
        "services": service_results,
        "status": runtime_status(entry),
    }


@_exclusive("down")
def runtime_down(entry: ProjectEntry, *, include_infra: bool = False) -> dict[str, Any]:
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        raise VaultError(f"No {MANIFEST_REL_PATH} found in project '{entry.slug}'")

    service_results: list[dict[str, Any]] = []
    for name in reversed(list(manifest.services.keys())):
        service_results.append(stop_service(entry, manifest, name))

    infra_results: list[dict[str, Any]] = []
    if include_infra:
        for inf in reversed(list(manifest.infra.values())):
            infra_results.append(_stop_infra_one(entry, inf))

    return {
        "project": entry.slug,
        "services": service_results,
        "infra": infra_results,
        "status": runtime_status(entry),
    }


@_exclusive("restart")
def runtime_restart(entry: ProjectEntry, service_name: str) -> dict[str, Any]:
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        raise VaultError(f"No {MANIFEST_REL_PATH} found in project '{entry.slug}'")
    stop_res = stop_service(entry, manifest, service_name)
    start_res = start_service(entry, manifest, service_name, skip_if_external=False)
    return {"stop": stop_res, "start": start_res, "status": runtime_status(entry)}


@_exclusive("stop")
def runtime_stop(entry: ProjectEntry, service_name: str) -> dict[str, Any]:
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        raise VaultError(f"No {MANIFEST_REL_PATH} found in project '{entry.slug}'")
    stop_res = stop_service(entry, manifest, service_name)
    if stop_res["action"] == "stop_failed":
        raise VaultError(f"Could not stop '{service_name}': {'; '.join(stop_res['notes'])}")
    return {"stop": stop_res, "status": runtime_status(entry)}


@_exclusive("switch")
def runtime_switch(
    entry: ProjectEntry,
    service_name: str,
    worktree_arg: str | None = None,
    *,
    include_group: bool = False,
) -> dict[str, Any]:
    """Switch one service (or its entire switch_group) to a different git worktree."""
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        raise VaultError(f"No {MANIFEST_REL_PATH} found in project '{entry.slug}'")

    primary = manifest.services.get(service_name)
    if primary is None:
        raise VaultError(f"Unknown service '{service_name}'")

    targets = [primary]
    if include_group and primary.switch_group:
        for svc in manifest.services.values():
            if svc.name != primary.name and svc.switch_group == primary.switch_group and svc.source == primary.source:
                targets.append(svc)

    wt_path = _resolve_worktree(entry, primary.source, worktree_arg)

    # Validate links and workdirs BEFORE stopping any running service!
    for svc in targets:
        workdir = (wt_path / svc.workdir).resolve() if svc.workdir else wt_path
        if not workdir.is_dir():
            raise VaultError(f"Worktree '{wt_path}' has no directory '{svc.workdir}' for '{svc.name}'")
        ensure_service_links(entry.slug, svc, wt_path)

    switched: list[dict[str, Any]] = []
    for svc in targets:
        stop_service(entry, manifest, svc.name)
        res = start_service(
            entry, manifest, svc.name, worktree_arg=str(wt_path), skip_if_external=False
        )
        switched.append(res)

    return {
        "project": entry.slug,
        "worktree": str(wt_path),
        "switched": switched,
        "status": runtime_status(entry),
    }


def read_service_logs(
    entry: ProjectEntry,
    service_name: str,
    *,
    lines: int = 150,
    search: str | None = None,
) -> dict[str, Any]:
    """Read tail lines (optionally filtered) from a service's or infra's log file."""
    log_file = service_log_path(entry.slug, service_name)
    if not log_file.is_file():
        return {
            "project": entry.slug,
            "service": service_name,
            "path": str(log_file),
            "exists": False,
            "lines": [],
            "text": "",
        }
    max_lines = max(1, min(lines, 2000))
    raw_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    if search:
        needle = search.lower()
        raw_lines = [l for l in raw_lines if needle in l.lower()]
    tail = raw_lines[-max_lines:]
    return {
        "project": entry.slug,
        "service": service_name,
        "path": str(log_file),
        "exists": True,
        "total_lines": len(raw_lines),
        "lines": tail,
        "text": "\n".join(tail),
    }
