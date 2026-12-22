"""The commands that change what is running: up, down, restart, stop and switch."""

from __future__ import annotations

from typing import Any

from dusk.core.vault import VaultError
from dusk.registry import ProjectEntry
from dusk.runtime.envs import ensure_service_links
from dusk.runtime.manifest import (
    MANIFEST_REL_PATH,
    ServiceSpec,
    load_manifest,
    load_valid_manifest,
    switch_targets,
    with_dependencies,
)
from dusk.runtime.ownership import Replace, observe, refuse_unapproved
from dusk.runtime.processes import lost_services, process_table
from dusk.runtime.services import (
    Launch,
    confirm_dependencies,
    confirm_workers,
    failed_action,
    start_infra_one,
    start_service,
    stop_infra_one,
    stop_service,
)
from dusk.runtime.state import exclusive
from dusk.runtime.status import lost_warnings, runtime_status
from dusk.runtime.worktrees import resolve_worktree


@exclusive("up")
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

    A failure does not end the command. Everything gets a row, and only what depends on a failed
    entry is skipped. `ok` is False if anything required failed or was skipped for that reason.
    """
    manifest = load_valid_manifest(entry)

    for name in services or []:
        if name not in manifest.services:
            raise VaultError(f"Unknown service '{name}'. Available: {', '.join(manifest.services)}")
    wanted = {*manifest.infra, *manifest.services}
    if services:
        wanted = with_dependencies(manifest, services) if with_deps else set(services)

    infra_results: list[dict[str, Any]] = []
    if start_infra:
        for inf in manifest.infra.values():
            if inf.name not in wanted:
                continue
            infra_results.append(start_infra_one(entry, inf))

    overrides = worktree_overrides or {}
    service_results: list[dict[str, Any]] = []
    pending: list[Launch] = []
    for name, svc in manifest.services.items():
        if name not in wanted:
            continue
        confirm_dependencies(entry.slug, svc, pending, service_results)
        reason = _missing_dependencies(svc, infra_results, service_results)
        if reason and observe(entry, svc).state == "DOWN":
            action = "skipped_optional" if svc.optional else "skipped"
            service_results.append({"name": name, "action": action, "reason": reason})
            continue
        wt_override = overrides.get(name) or overrides.get(svc.source)
        try:
            row = start_service(
                entry,
                manifest,
                name,
                worktree_arg=wt_override,
                replace=None if reason else (replace or {}).get(name),
                pending=pending,
            )
        except VaultError as exc:
            row = {"name": name, "action": failed_action(svc), "reason": str(exc)}
        service_results.append(row)
    confirm_workers(entry.slug, pending, service_results)

    return {
        "project": entry.slug,
        "ok": not any(row["action"] == "failed" for row in infra_results)
        and not any(row["action"] in ("failed", "skipped") for row in service_results),
        "infra": infra_results,
        "services": service_results,
        "warnings": lost_warnings(entry, manifest, process_table()),
        "status": runtime_status(entry),
    }


def _missing_dependencies(
    svc: ServiceSpec, infra_rows: list[dict[str, Any]], service_rows: list[dict[str, Any]]
) -> str:
    """Why a service cannot start, or an empty string. Optional dependencies do not hold it back."""
    unavailable = {row["name"]: "failed" for row in infra_rows if row["action"] == "failed"}
    for row in service_rows:
        if row["action"] in ("failed", "skipped"):
            unavailable[row["name"]] = "failed" if row["action"] == "failed" else "was skipped"
    return "; ".join(f"needs {dep}, which {unavailable[dep]}" for dep in svc.depends_on if dep in unavailable)


@exclusive("down")
def runtime_down(entry: ProjectEntry, *, include_infra: bool = False) -> dict[str, Any]:
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        raise VaultError(f"No {MANIFEST_REL_PATH} found in project '{entry.slug}'")

    service_results: list[dict[str, Any]] = []
    lost = lost_services(entry.slug, manifest.services, process_table())
    for name in [*lost, *reversed(manifest.services)]:
        service_results.append(stop_service(entry, manifest, name))

    infra_results: list[dict[str, Any]] = []
    if include_infra:
        for inf in reversed(list(manifest.infra.values())):
            infra_results.append(stop_infra_one(entry, inf))

    return {
        "project": entry.slug,
        "ok": not any(row["action"] == "stop_failed" for row in [*service_results, *infra_results]),
        "services": service_results,
        "infra": infra_results,
        "status": runtime_status(entry),
    }


@exclusive("restart")
def runtime_restart(
    entry: ProjectEntry, service_name: str, *, replace: Replace | None = None
) -> dict[str, Any]:
    manifest = load_valid_manifest(entry)
    refuse_unapproved(entry, switch_targets(manifest, service_name, False), replace)
    stop_res = stop_service(entry, manifest, service_name)
    start_res = start_service(entry, manifest, service_name, replace=(replace or {}).get(service_name))
    if start_res["action"] == "skipped_external":
        raise VaultError(f"'{service_name}' was not started: {start_res['reason']}")
    return {"stop": stop_res, "start": start_res, "status": runtime_status(entry)}


@exclusive("stop")
def runtime_stop(entry: ProjectEntry, service_name: str) -> dict[str, Any]:
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        raise VaultError(f"No {MANIFEST_REL_PATH} found in project '{entry.slug}'")
    stop_res = stop_service(entry, manifest, service_name)
    if stop_res["action"] in ("stop_failed", "left_external"):
        raise VaultError(f"Could not stop '{service_name}': {'; '.join(stop_res['notes'])}")
    return {"stop": stop_res, "status": runtime_status(entry)}


@exclusive("switch")
def runtime_switch(
    entry: ProjectEntry,
    service_name: str,
    worktree_arg: str | None = None,
    *,
    include_group: bool = False,
    replace: Replace | None = None,
) -> dict[str, Any]:
    """Switch one service (or its entire switch_group) to a different git worktree."""
    manifest = load_valid_manifest(entry)

    targets = switch_targets(manifest, service_name, include_group)
    primary = manifest.services[service_name]
    wt_path = resolve_worktree(entry, primary.source, worktree_arg)

    # Validate links and workdirs BEFORE stopping any running service!
    for svc in targets:
        workdir = (wt_path / svc.workdir).resolve() if svc.workdir else wt_path
        if not workdir.is_dir():
            raise VaultError(f"Worktree '{wt_path}' has no directory '{svc.workdir}' for '{svc.name}'")
        ensure_service_links(entry.slug, svc, wt_path)

    refuse_unapproved(entry, targets, replace)

    switched: list[dict[str, Any]] = []
    pending: list[Launch] = []
    for svc in targets:
        confirm_dependencies(entry.slug, svc, pending, switched)
        _raise_failed(switched)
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
    confirm_workers(entry.slug, pending, switched)
    _raise_failed(switched)

    return {
        "project": entry.slug,
        "worktree": str(wt_path),
        "switched": switched,
        "status": runtime_status(entry),
    }


def _raise_failed(rows: list[dict[str, Any]]) -> None:
    failures = [row["reason"] for row in rows if row["action"] == "failed"]
    if failures:
        raise VaultError("\n".join(failures))
