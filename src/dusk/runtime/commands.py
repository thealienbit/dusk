"""The commands that change what is running: up, down, restart, stop and switch."""

from __future__ import annotations

from typing import Any

from dusk.core.vault import VaultError
from dusk.registry import ProjectEntry
from dusk.runtime.envs import ensure_service_links
from dusk.runtime.manifest import (
    MANIFEST_REL_PATH,
    _load_valid_manifest,
    _switch_targets,
    _with_dependencies,
    load_manifest,
)
from dusk.runtime.ownership import Replace, _refuse_unapproved
from dusk.runtime.services import (
    _Launch,
    _confirm_dependencies,
    _confirm_workers,
    _start_infra_one,
    _stop_infra_one,
    start_service,
    stop_service,
)
from dusk.runtime.state import _exclusive
from dusk.runtime.status import runtime_status
from dusk.runtime.worktrees import _resolve_worktree


@_exclusive("up")
def runtime_up(
    entry: ProjectEntry,
    *,
    services: list[str] | None = None,
    worktree_overrides: dict[str, str] | None = None,
    start_infra: bool = True,
    with_deps: bool = True,
    replace: Replace | None = None,
) -> dict[str, Any]:
    """Start infra and services in the order the manifest lists them.

    With `services`, start only those and what they depend on, or just those without `with_deps`.
    """
    manifest = _load_valid_manifest(entry)

    for name in services or []:
        if name not in manifest.services:
            raise VaultError(f"Unknown service '{name}'. Available: {', '.join(manifest.services)}")
    wanted = {*manifest.infra, *manifest.services}
    if services:
        wanted = _with_dependencies(manifest, services) if with_deps else set(services)

    infra_results: list[dict[str, Any]] = []
    if start_infra:
        for inf in manifest.infra.values():
            if inf.name not in wanted:
                continue
            infra_results.append(_start_infra_one(entry, inf))

    overrides = worktree_overrides or {}
    service_results: list[dict[str, Any]] = []
    pending: list[_Launch] = []
    for name, svc in manifest.services.items():
        if name not in wanted:
            continue
        _confirm_dependencies(entry.slug, svc, pending, service_results)
        wt_override = overrides.get(name) or overrides.get(svc.source)
        service_results.append(
            start_service(
                entry,
                manifest,
                name,
                worktree_arg=wt_override,
                replace=(replace or {}).get(name),
                pending=pending,
            )
        )
    _confirm_workers(entry.slug, pending, service_results)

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
def runtime_restart(
    entry: ProjectEntry, service_name: str, *, replace: Replace | None = None
) -> dict[str, Any]:
    manifest = _load_valid_manifest(entry)
    _refuse_unapproved(entry, _switch_targets(manifest, service_name, False), replace)
    stop_res = stop_service(entry, manifest, service_name)
    start_res = start_service(entry, manifest, service_name, replace=(replace or {}).get(service_name))
    if start_res["action"] == "skipped_external":
        raise VaultError(f"'{service_name}' was not started: {start_res['reason']}")
    return {"stop": stop_res, "start": start_res, "status": runtime_status(entry)}


@_exclusive("stop")
def runtime_stop(entry: ProjectEntry, service_name: str) -> dict[str, Any]:
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        raise VaultError(f"No {MANIFEST_REL_PATH} found in project '{entry.slug}'")
    stop_res = stop_service(entry, manifest, service_name)
    if stop_res["action"] in ("stop_failed", "left_external"):
        raise VaultError(f"Could not stop '{service_name}': {'; '.join(stop_res['notes'])}")
    return {"stop": stop_res, "status": runtime_status(entry)}


@_exclusive("switch")
def runtime_switch(
    entry: ProjectEntry,
    service_name: str,
    worktree_arg: str | None = None,
    *,
    include_group: bool = False,
    replace: Replace | None = None,
) -> dict[str, Any]:
    """Switch one service (or its entire switch_group) to a different git worktree."""
    manifest = _load_valid_manifest(entry)

    targets = _switch_targets(manifest, service_name, include_group)
    primary = manifest.services[service_name]
    wt_path = _resolve_worktree(entry, primary.source, worktree_arg)

    # Validate links and workdirs BEFORE stopping any running service!
    for svc in targets:
        workdir = (wt_path / svc.workdir).resolve() if svc.workdir else wt_path
        if not workdir.is_dir():
            raise VaultError(f"Worktree '{wt_path}' has no directory '{svc.workdir}' for '{svc.name}'")
        ensure_service_links(entry.slug, svc, wt_path)

    _refuse_unapproved(entry, targets, replace)

    switched: list[dict[str, Any]] = []
    pending: list[_Launch] = []
    for svc in targets:
        _confirm_dependencies(entry.slug, svc, pending, switched)
        stop_service(entry, manifest, svc.name)
        res = start_service(
            entry,
            manifest,
            svc.name,
            worktree_arg=str(wt_path),
            replace=(replace or {}).get(svc.name),
            pending=pending,
        )
        if res["action"] == "skipped_external":
            raise VaultError(f"'{svc.name}' was not started: {res['reason']}")
        switched.append(res)
    _confirm_workers(entry.slug, pending, switched)

    return {
        "project": entry.slug,
        "worktree": str(wt_path),
        "switched": switched,
        "status": runtime_status(entry),
    }
