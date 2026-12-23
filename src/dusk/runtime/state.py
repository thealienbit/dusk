"""Where Dusk keeps a project's local runtime files, and the lock that guards them."""

from __future__ import annotations

import datetime as dt
import fcntl
import functools
import json
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from dusk.common.errors import DuskError
from dusk.common.files import content_hash
from dusk.constants import get_home
from dusk.registry import ProjectEntry

_LOG_LIMIT = 50 * 1024 * 1024  # bytes; a larger log is set aside when its service next starts


def runtime_root(slug: str) -> Path:
    root = get_home() / "runtime" / slug
    for sub in ("env", "venvs", "logs", "pids"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def _state_path(slug: str) -> Path:
    return runtime_root(slug) / "state.json"


def load_state(slug: str) -> dict[str, Any]:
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


def save_state(slug: str, state: dict[str, Any]) -> None:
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
            raise DuskError(f"Another runtime command is running for '{slug}'{detail}") from None
        lock.truncate(0)
        lock.write(f"{command} (pid {os.getpid()}, started {dt.datetime.now():%H:%M})")
        lock.flush()
        try:
            yield
        finally:
            lock.truncate(0)


def exclusive(command: str) -> Callable[[Callable[..., dict[str, Any]]], Callable[..., dict[str, Any]]]:
    """Run a function that takes a project entry first while holding that project's runtime lock."""

    def decorate(func: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
        @functools.wraps(func)
        def locked(entry: ProjectEntry, *args: Any, **kwargs: Any) -> dict[str, Any]:
            with _runtime_lock(entry.slug, command):
                return func(entry, *args, **kwargs)

        return locked

    return decorate


def safe_name(name: str, kind: str) -> str:
    cleaned = name.strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or cleaned in (".", ".."):
        raise DuskError(f"Invalid {kind} name: {name!r}")
    return cleaned


def shared_env_path(slug: str, env_name: str) -> Path:
    return runtime_root(slug) / "env" / safe_name(env_name, "shared env")


def shared_venv_path(slug: str, venv_name: str) -> Path:
    return runtime_root(slug) / "venvs" / safe_name(venv_name, "shared venv")


def service_log_path(slug: str, service_name: str) -> Path:
    return runtime_root(slug) / "logs" / f"{safe_name(service_name, 'log')}.log"


def service_pid_path(slug: str, service_name: str) -> Path:
    return runtime_root(slug) / "pids" / f"{safe_name(service_name, 'pid')}.pid"


class StaleFileError(DuskError):
    """Someone else changed a file while it was being edited."""


def check_unchanged(path: Path, base_hash: str) -> None:
    """Refuse to overwrite a file that no longer has the text the editor started from."""
    current = path.read_text(encoding="utf-8") if path.is_file() else ""
    if content_hash(current) != base_hash:
        raise StaleFileError(f"{path.name} changed on disk since you opened it, so it was not saved.")


def rotate_log(path: Path) -> None:
    """Set a log aside as `<name>.log.1` if it is over the limit, replacing the previous one."""
    try:
        if path.stat().st_size > _LOG_LIMIT:
            os.replace(path, path.with_name(f"{path.name}.1"))
    except OSError:
        pass  # a log that cannot be moved must not keep a service from starting


def append_log(path: Path, line: str) -> None:
    ts = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"[dusk {ts}] {line}\n")
