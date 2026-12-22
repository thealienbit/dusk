"""Reports what is running, and reads service logs. Changes nothing."""

from __future__ import annotations

import os
from collections import deque
from pathlib import Path
from typing import Any

from dusk.registry import ProjectEntry
from dusk.runtime.envs import list_shared_envs
from dusk.runtime.manifest import (
    MANIFEST_REL_PATH,
    RuntimeManifest,
    load_manifest,
    manifest_path,
    validate_manifest,
)
from dusk.runtime.ownership import observe
from dusk.runtime.processes import Proc, lost_services, port_open, process_table
from dusk.runtime.state import runtime_root, service_log_path
from dusk.runtime.worktrees import saved_worktree, worktree_git_info

_BLOCK = 64 * 1024  # bytes to read from a log at a time
_TAIL_LIMIT = 8 * 1024 * 1024  # most bytes to read when asked for the last lines


def active_runtime_worktrees(entry: ProjectEntry) -> dict[str, str]:
    """Return {repo_name: resolved_worktree_path} for repos with a service that Dusk is running."""
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        return {}
    active: dict[str, str] = {}
    table = process_table()
    for svc in manifest.services.values():
        if svc.source in active or svc.source not in entry.source_configs:
            continue
        if not entry.source_configs[svc.source].path.is_dir():
            continue
        if observe(entry, svc, table).state == "up":
            active[svc.source] = str(saved_worktree(entry, entry.slug, svc).resolve())
    return active


def lost_warnings(entry: ProjectEntry, manifest: RuntimeManifest, table: dict[int, Proc]) -> list[str]:
    return [
        f"{name} is still running, but it is no longer in {MANIFEST_REL_PATH}. "
        f"Stop it with: dusk run stop {name} -p {entry.slug}"
        for name in lost_services(entry.slug, manifest.services, table)
    ]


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
    table = process_table()
    warnings.extend(lost_warnings(entry, manifest, table))
    for svc in manifest.services.values():
        observed = observe(entry, svc, table)
        state = observed.state
        wt_path: Path | None = None
        branch: str | None = None
        dirty = 0
        if svc.source in entry.source_configs and entry.source_configs[svc.source].path.is_dir():
            wt_path = saved_worktree(entry, entry.slug, svc)
            branch, dirty = worktree_git_info(wt_path)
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
                "pid": observed.pid,
                "external": observed.external,
                "worktree": str(wt_path) if wt_path else None,
                "worktree_name": wt_path.name if wt_path else None,
                "branch": branch,
                "uncommitted": dirty,
                "switch_group": svc.switch_group,
                "optional": svc.optional,
                "log_path": str(log_file),
                "has_log": log_file.is_file() and log_file.stat().st_size > 0,
                "links": dict(svc.links),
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


def read_service_logs(
    entry: ProjectEntry,
    service_name: str,
    *,
    lines: int = 150,
    search: str | None = None,
) -> dict[str, Any]:
    """Read the last lines of a service's or infra's log, or the last ones that contain `search`."""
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
    tail = _last_matches(log_file, search, max_lines) if search else _last_lines(log_file, max_lines)
    return {
        "project": entry.slug,
        "service": service_name,
        "path": str(log_file),
        "exists": True,
        "lines": tail,
        "text": "\n".join(tail),
    }


def _last_lines(path: Path, count: int) -> list[str]:
    """The last lines of a file, read backwards so that the size of the file does not matter."""
    blocks: list[bytes] = []
    newlines = 0
    with path.open("rb") as fh:
        end = pos = fh.seek(0, os.SEEK_END)
        # One newline more than needed, because the first line read is usually cut off
        while pos > 0 and newlines <= count and end - pos < _TAIL_LIMIT:
            step = min(_BLOCK, pos)
            pos -= step
            fh.seek(pos)
            blocks.append(fh.read(step))
            newlines += blocks[-1].count(b"\n")
    return b"".join(reversed(blocks)).decode("utf-8", errors="replace").splitlines()[-count:]


def _last_matches(path: Path, search: str, count: int) -> list[str]:
    needle = search.lower()
    found: deque[str] = deque(maxlen=count)
    with path.open(encoding="utf-8", errors="replace") as fh:
        # The size limit only matters for a file without line breaks
        while line := fh.readline(_BLOCK):
            if needle in line.lower():
                found.append(line.rstrip("\n"))
    return list(found)
