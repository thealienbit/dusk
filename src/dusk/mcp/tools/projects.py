"""Choose a project, and see its state at a glance."""

from __future__ import annotations

from typing import Any, Literal

from dusk.agentcontext.guide import full_guide
from dusk.agentcontext.rules import project_rules
from dusk.agentcontext.setup import setup_guide
from dusk.excalidraw.runner import discover_diagrams
from dusk.mcp.session import DuskSession
from dusk.mcp.tools import ToolDecorator


def register(tool: ToolDecorator, session: DuskSession) -> None:
    @tool()
    def dusk_guide(topic: Literal["setup"] | None = None) -> str:
        """How to use Dusk's vault, runtime and diagrams, how the user works with agents, and the
        active project's own rules. Read it before you write a page or if you are new to Dusk.
        topic="setup" returns only the steps for setting up the active project in Dusk."""
        if topic == "setup":
            entry, _ = session.require_active()
            return setup_guide(entry.slug)
        rules = project_rules(session.registry.get(session.active_slug)) if session.active_slug else ""
        return f"{full_guide()}\n{rules}" if rules else full_guide()

    @tool()
    def list_projects() -> dict[str, Any]:
        """List all registered Dusk project vaults, their source repos, and which project is active."""
        entries = session.registry.list_projects()
        return {
            "active_project": session.active_slug,
            "projects": [entry.public_dict(active=(entry.slug == session.active_slug)) for entry in entries],
        }

    @tool()
    def select_project(project: str | None = None, path: str | None = None) -> dict[str, Any]:
        """Select the active project vault for this MCP session. Pass either `project` (slug)
        or `path` (e.g. your current repository directory) to auto-match."""
        result = session.select_project(project=project, path=path)
        if project_rules(session.registry.get(result["selected"]["slug"])):
            result["next"] = "This project has its own rules: call `dusk_guide` to read them."
        return result

    @tool()
    def project_status() -> dict[str, Any]:
        """Summarize the active project: active epics, active task count, stale pages,
        unresolved links, and configured diagrams."""
        entry, vault = session.require_active()
        active_epics = vault.query(
            zone="work",
            page_type="epic",
            where=[{"field": "status", "op": "eq", "value": "active"}],
            fields=["status", "owner", "updated"],
        )
        active_tasks = vault.query(
            zone="work",
            page_type="task",
            where=[{"field": "status", "op": "eq", "value": "active"}],
            fields=["status", "priority", "epic", "owner"],
        )
        stale_pages = vault.query(stale=True, fields=["type", "source_repo", "updated", "ttl_days"])
        unresolved = vault.links(unresolved=True)["unresolved"]
        diagrams = discover_diagrams(entry.vault_path)
        return {
            "project": entry.public_dict(active=True),
            "active_epics": active_epics["rows"],
            "active_tasks_count": active_tasks["total"],
            "stale_pages_count": stale_pages["total"],
            "unresolved_links_count": len(unresolved),
            "diagrams": sorted(diagrams["drawings"].keys()),
        }
