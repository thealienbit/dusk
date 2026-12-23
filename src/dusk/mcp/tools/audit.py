"""Find pages that no longer match their source code."""

from __future__ import annotations

from typing import Any

from dusk.mcp.session import DuskSession
from dusk.mcp.tools import ToolDecorator
from dusk.vault.audit import audit as run_audit, build_refresh_queue


def register(tool: ToolDecorator, session: DuskSession) -> None:
    @tool()
    def audit(
        graph_only: bool = False,
        only_sources: list[str] | None = None,
        full: bool = False,
        write: bool = False,
        fetch: bool = False,
    ) -> dict[str, Any]:
        """Run deterministic drift and graph validation against the active project's vault
        and each source repository's tracked branch (set fetch=true to fetch origin first)."""
        entry, _ = session.require_active()
        findings = run_audit(
            entry.vault_path,
            roots=entry.source_configs,
            only_sources=set(only_sources or []),
            graph_only=graph_only,
            write=write,
            full=full,
            fetch=fetch,
        )
        items = [f.to_dict() for f in findings]
        return {
            "project": entry.slug,
            "clean": len(items) == 0,
            "error_count": sum(1 for f in findings if f.level == "error"),
            "drift_count": sum(1 for f in findings if f.level == "drift"),
            "findings": items,
        }

    @tool()
    def refresh_queue(
        only_sources: list[str] | None = None,
        full: bool = False,
        fetch: bool = False,
    ) -> dict[str, Any]:
        """Return the bounded agent refresh work queue for systems/ and reference/ pages
        showing source_paths, tracked_ref, last_validated_commit, target_commit, and changed files."""
        entry, _ = session.require_active()
        result = build_refresh_queue(
            entry.vault_path,
            roots=entry.source_configs,
            only_sources=set(only_sources or []),
            full=full,
            fetch=fetch,
        )
        return {"project": entry.slug, **result}
