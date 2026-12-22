"""Which git worktree a service runs from."""

from __future__ import annotations

import subprocess
from pathlib import Path

from dusk.core.vault import VaultError
from dusk.core.worktrees import list_repo_worktrees
from dusk.registry import ProjectEntry
from dusk.runtime.manifest import ServiceSpec
from dusk.runtime.state import _load_state, _save_state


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
