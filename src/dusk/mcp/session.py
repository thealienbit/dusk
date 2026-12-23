"""Which project an MCP connection is working on."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from dusk.common.errors import DuskError
from dusk.registry import ProjectEntry, Registry
from dusk.vault.vault import Vault


class DuskSession:
    """Holds the selected project. Every tool of one connection shares it."""

    def __init__(self, registry: Registry | None = None, initial_project: str | None = None) -> None:
        self.registry = registry or Registry()
        self.active_slug: str | None = None
        if initial_project:
            self.select_project(project=initial_project)

    def select_project(self, project: str | None = None, path: str | None = None) -> dict[str, Any]:
        if project:
            entry = self.registry.get(project)
        elif path:
            entry = self.registry.match_path(Path(path))
            if entry is None:
                available = [p.slug for p in self.registry.list_projects()]
                raise DuskError(
                    f"no registered project matches path {path!r}; available projects: {available}"
                )
        else:
            raise DuskError("pass `project` (slug) or `path` (repo or vault directory) to select_project")

        vault = entry.open_vault()
        config = vault.config()
        self.active_slug = entry.slug
        return {
            "selected": entry.public_dict(active=True),
            "areas": config.get("zones", {}).get("systems", {}).get("areas", []),
            "zones": list(config.get("zones", {}).keys()),
        }

    def require_active(self) -> tuple[ProjectEntry, Vault]:
        if not self.active_slug:
            available = [p.slug for p in self.registry.list_projects()]
            if available:
                raise DuskError(
                    f"no project selected; call select_project first. Available projects: {', '.join(available)}"
                )
            raise DuskError("no project selected and no projects registered yet; run `dusk init` first")
        entry = self.registry.get(self.active_slug)
        return entry, entry.open_vault()
