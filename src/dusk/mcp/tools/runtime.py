"""See what the project's services are doing. Read-only: only the CLI and the UI start or stop them."""

from __future__ import annotations

from typing import Any

from dusk.mcp.session import DuskSession
from dusk.mcp.tools import ToolDecorator
from dusk.runtime import (
    list_shared_envs,
    load_manifest,
    manifest_path,
    read_service_logs,
    runtime_root,
    runtime_status as get_runtime_status,
    validate_manifest,
)


def register(tool: ToolDecorator, session: DuskSession) -> None:
    @tool()
    def runtime_manifest() -> dict[str, Any]:
        """Read the active project's _meta/runtime.yaml manifest, validation errors, and
        local shared env readiness (read-only; runtime services are managed via `dusk run` CLI)."""
        entry, _ = session.require_active()
        manifest = load_manifest(entry.vault_path)
        if manifest is None:
            return {
                "project": entry.slug,
                "configured": False,
                "manifest_path": str(manifest_path(entry.vault_path)),
                "runtime_dir": str(runtime_root(entry.slug)),
                "manifest": None,
                "errors": [],
                "shared_envs": list_shared_envs(entry),
            }
        return {
            "project": entry.slug,
            "configured": True,
            "manifest_path": str(manifest.path),
            "runtime_dir": str(runtime_root(entry.slug)),
            "manifest": manifest.to_dict(),
            "errors": validate_manifest(entry, manifest),
            "shared_envs": list_shared_envs(entry),
        }

    @tool()
    def runtime_status() -> dict[str, Any]:
        """Inspect live local runtime status for the active project: infra, services,
        ports, PIDs, active git worktrees/branches, and shared env status (read-only)."""
        entry, _ = session.require_active()
        return get_runtime_status(entry)

    @tool()
    def runtime_logs(
        service: str,
        lines: int = 150,
        search: str | None = None,
    ) -> dict[str, Any]:
        """Read recent log lines (optionally filtered by substring) from a running or stopped
        project service (or 'infra') to debug errors and inspect stack traces."""
        entry, _ = session.require_active()
        return read_service_logs(entry, service, lines=lines, search=search)
