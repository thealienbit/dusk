"""Reports what is running, and reads service logs. Changes nothing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from dusk.registry import ProjectEntry
from dusk.runtime.envs import list_shared_envs
from dusk.runtime.manifest import load_manifest, manifest_path, validate_manifest
from dusk.runtime.ownership import _observe
from dusk.runtime.processes import _process_table, port_open
from dusk.runtime.state import runtime_root, service_log_path
from dusk.runtime.worktrees import _saved_worktree, _worktree_git_info


def active_runtime_worktrees(entry: ProjectEntry) -> dict[str, str]:
    """Return {repo_name: resolved_worktree_path} for repos with a service that Dusk is running."""
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        return {}
    active: dict[str, str] = {}
    table = _process_table()
    for svc in manifest.services.values():
        if svc.source in active or svc.source not in entry.source_configs:
            continue
        if not entry.source_configs[svc.source].path.is_dir():
            continue
        if _observe(entry, svc, table).state == "up":
            active[svc.source] = str(_saved_worktree(entry, entry.slug, svc).resolve())
    return active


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
    table = _process_table()
    for svc in manifest.services.values():
        observed = _observe(entry, svc, table)
        state = observed.state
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
