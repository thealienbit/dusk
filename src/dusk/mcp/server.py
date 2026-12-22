"""User-level multi-project stdio MCP server for Dusk documentation vaults."""

from __future__ import annotations

import functools
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from dusk.common.errors import DuskError
from dusk.constants import APP_NAME, __version__
from dusk.excalidraw.guide import GUIDE_HINT, diagram_guide as get_diagram_guide
from dusk.excalidraw.runner import (
    build_diagrams,
    check_diagrams,
    discover_diagrams,
    render_diagram,
)
from dusk.registry import ProjectEntry, Registry
from dusk.runtime import (
    MANIFEST_REL_PATH,
    list_shared_envs,
    load_manifest,
    manifest_path,
    read_service_logs,
    runtime_root,
    runtime_status as get_runtime_status,
    validate_manifest,
)
from dusk.vault.audit import audit as run_audit, build_refresh_queue
from dusk.vault.vault import Vault


INSTRUCTIONS = """\
Dusk manages multiple project documentation vaults from one user-level MCP server.
Call `list_projects` or `select_project(project=..., path=...)` first to bind the active
project for this session. After selecting a project, all vault, audit, and diagram tools
operate on that project's vault.

Rules enforced by the vault tools:
- Prefer `create`, `update`, and `move` over editing vault files directly.
- Pass the `hash` from `read` as `expected_hash` on `update`/`move` to avoid clobbering edits.
- In-progress work lives in `work/<epic>/`; nothing new goes in the vault root.
- `decisions/` is append-only (only `superseded_by`); `archive/` is frozen.
- Pushed zones (`systems/`, `reference/`, `decisions/`, `archive/`, `Home.md`) may not link into `work/`.
- Use `refresh_queue` / `audit` to detect drift between source repos and `systems/`/`reference/` docs.
- Before writing or changing a diagram, call `diagram_guide`: it has the module format, layouts and an example.

How pages should read (full guide: `_meta/WRITING.md` in the vault; read it before `create` or `update`):
- Write for a developer who is new to the project. One idea per sentence; aim for under 25 words.
- Use a list or a table for more than three things.
- Say what a thing does before naming its file. Name the file, not every function.
- One page, one job: link to the page that covers a topic instead of repeating it.
- When you update a page, rewrite the section so it still reads well; do not append clauses.
- Look in `work/` and `archive/` for why a change was made, but write only what the code confirms.

Runtime:
- Runtime observability (`runtime_manifest`, `runtime_status`, `runtime_logs`) is strictly read-only:
  agents may help author `_meta/runtime.yaml` and read service logs for debugging, but never start,
  stop, or switch runtime services — instruct the user to run `dusk run ...` CLI commands instead.
- Services start in the order `_meta/runtime.yaml` lists them, so list each service below everything in
  its `depends_on`. After editing the file, call `runtime_manifest` and fix any `errors` it returns.
"""


class DuskSession:
    """Stateful session controller holding the currently selected project vault."""

    def __init__(self, registry: Registry | None = None, initial_project: str | None = None) -> None:
        self.registry = registry or Registry()
        self.active_slug: str | None = None
        if initial_project:
            self.select_project(project=initial_project)

    def list_projects(self) -> dict[str, Any]:
        entries = self.registry.list_projects()
        return {
            "active_project": self.active_slug,
            "projects": [entry.public_dict(active=(entry.slug == self.active_slug)) for entry in entries],
        }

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

    def project_status(self) -> dict[str, Any]:
        entry, vault = self.require_active()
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

    # --- Vault operations ---

    def list(
        self,
        path: str = "",
        recursive: bool = False,
        type: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        _, vault = self.require_active()
        return vault.list(path, recursive, type, limit, cursor)

    def read(self, path: str, section: str | None = None) -> dict[str, Any]:
        _, vault = self.require_active()
        return vault.read(path, section)

    def search(
        self,
        query: str,
        scope: str = "both",
        zone: str | None = None,
        path_prefix: str | None = None,
        tag: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        _, vault = self.require_active()
        return vault.search(query, scope, zone, path_prefix, tag, limit)

    def query(
        self,
        where: list[dict[str, Any]] | None = None,
        zone: str | None = None,
        type: str | None = None,
        stale: bool = False,
        fields: list[str] | None = None,
        sort: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        _, vault = self.require_active()
        return vault.query(where, zone, type, stale, fields, sort, limit)

    def links(
        self,
        path: str | None = None,
        direction: str = "both",
        depth: int = 1,
        unresolved: bool = False,
    ) -> dict[str, Any]:
        _, vault = self.require_active()
        return vault.links(path, direction, depth, unresolved)

    def create(
        self,
        type: str,
        title: str,
        epic: str | None = None,
        area: str | None = None,
        task_id: str | None = None,
        frontmatter: dict[str, Any] | None = None,
        body: str | None = None,
        path: str | None = None,
    ) -> dict[str, Any]:
        _, vault = self.require_active()
        return vault.create(type, title, epic, area, task_id, frontmatter, body, path)

    def update(
        self, path: str, ops: list[dict[str, Any]], expected_hash: str | None = None
    ) -> dict[str, Any]:
        _, vault = self.require_active()
        return vault.update(path, ops, expected_hash)

    def move(
        self,
        path: str,
        to: str,
        expected_hash: str | None = None,
        rewrite_links: bool = True,
    ) -> dict[str, Any]:
        _, vault = self.require_active()
        return vault.move(path, to, expected_hash, rewrite_links)

    # --- Audit operations ---

    def audit(
        self,
        graph_only: bool = False,
        only_sources: list[str] | None = None,
        full: bool = False,
        write: bool = False,
        fetch: bool = False,
    ) -> dict[str, Any]:
        entry, _ = self.require_active()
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

    def refresh_queue(
        self,
        only_sources: list[str] | None = None,
        full: bool = False,
        fetch: bool = False,
    ) -> dict[str, Any]:
        entry, _ = self.require_active()
        result = build_refresh_queue(
            entry.vault_path,
            roots=entry.source_configs,
            only_sources=set(only_sources or []),
            full=full,
            fetch=fetch,
        )
        return {"project": entry.slug, **result}

    # --- Excalidraw diagram operations ---

    def diagram_guide(self) -> dict[str, Any]:
        if not self.active_slug:
            return get_diagram_guide()
        entry, _ = self.require_active()
        return {"project": entry.slug, **get_diagram_guide(entry.vault_path)}

    def diagram_list(self) -> dict[str, Any]:
        entry, _ = self.require_active()
        info = discover_diagrams(entry.vault_path)
        hint = {} if info["drawings"] else {"hint": f"This project has no diagrams yet. {GUIDE_HINT}"}
        return {"project": entry.slug, **info, **hint}

    def diagram_check(
        self,
        name: str | None = None,
        modules: list[str] | None = None,
        font_scale: float = 1.6,
    ) -> dict[str, Any]:
        entry, _ = self.require_active()
        checked = check_diagrams(entry.vault_path, name=name, modules=modules, font_scale=font_scale)
        hint = {} if checked["results"] else {"hint": f"Nothing was checked: no diagrams yet. {GUIDE_HINT}"}
        return {"project": entry.slug, **checked, **hint}

    def diagram_build(
        self,
        name: str | None = None,
        font_scale: float = 1.6,
    ) -> dict[str, Any]:
        entry, _ = self.require_active()
        return {"project": entry.slug, **build_diagrams(entry.vault_path, name=name, font_scale=font_scale)}

    def diagram_render(
        self,
        target: str,
        out_path: str | None = None,
        width: int | None = None,
        height: int | None = None,
        font_scale: float = 1.6,
    ) -> dict[str, Any]:
        entry, _ = self.require_active()
        return {
            "project": entry.slug,
            **render_diagram(
                entry.vault_path,
                target=target,
                out_path=Path(out_path) if out_path else None,
                width=width,
                height=height,
                font_scale=font_scale,
            ),
        }

    # --- Read-only runtime observability (execution stays CLI / UI only) ---

    def runtime_manifest(self) -> dict[str, Any]:
        entry, _ = self.require_active()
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

    def runtime_status(self) -> dict[str, Any]:
        entry, _ = self.require_active()
        return get_runtime_status(entry)

    def runtime_logs(
        self,
        service: str,
        lines: int = 150,
        search: str | None = None,
    ) -> dict[str, Any]:
        entry, _ = self.require_active()
        return read_service_logs(entry, service, lines=lines, search=search)


def build_server(session: DuskSession | None = None) -> Any:
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError

    state = session or DuskSession()
    server = MCPServer(APP_NAME, version=__version__, instructions=INSTRUCTIONS)
    one_at_a_time = threading.Lock()

    def tool(name: str | None = None) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Register a tool that runs alone and reports its errors to the agent.

        The SDK runs tools in parallel threads, where two updates to a page would lose one of
        them. It also hides the text of any exception other than ToolError.
        """

        def register(fn: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(fn)
            def call(*args: Any, **kwargs: Any) -> Any:
                with one_at_a_time:
                    try:
                        return fn(*args, **kwargs)
                    except Exception as error:
                        raise ToolError(str(error)) from error

            return server.tool(name=name)(call)

        return register

    @tool()
    def list_projects() -> dict[str, Any]:
        """List all registered Dusk project vaults, their source repos, and which project is active."""
        return state.list_projects()

    @tool()
    def select_project(project: str | None = None, path: str | None = None) -> dict[str, Any]:
        """Select the active project vault for this MCP session. Pass either `project` (slug)
        or `path` (e.g. your current repository directory) to auto-match."""
        return state.select_project(project=project, path=path)

    @tool()
    def project_status() -> dict[str, Any]:
        """Summarize the active project: active epics, active task count, stale pages,
        unresolved links, and configured diagrams."""
        return state.project_status()

    @tool(name="list")
    def list_tool(
        path: str = "",
        recursive: bool = False,
        type: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """List a folder in the active vault (default: vault root). recursive=true lists every
        page below it. Filter by frontmatter type."""
        return state.list(path, recursive, type, limit, cursor)

    @tool()
    def read(path: str, section: str | None = None) -> dict[str, Any]:
        """Read a page: parsed frontmatter, body (or one section by heading path "A::B"),
        outgoing links, unresolved links, and a `hash` to pass to update/move."""
        return state.read(path, section)

    @tool()
    def search(
        query: str,
        scope: str = "both",
        zone: str | None = None,
        path_prefix: str | None = None,
        tag: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Lexical search in the active vault. query: words (all must appear), "exact phrase",
        or /regex/. scope: content, filename, or both."""
        return state.search(query, scope, zone, path_prefix, tag, limit)

    @tool()
    def query(
        where: list[dict[str, Any]] | None = None,
        zone: str | None = None,
        type: str | None = None,
        stale: bool = False,
        fields: list[str] | None = None,
        sort: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Filter pages by frontmatter. where: [{"field", "op", "value"}] with ops eq, ne, in,
        contains, exists, lt, gt (fields path and zone are also available). stale=true keeps
        pages past ttl_days."""
        return state.query(where, zone, type, stale, fields, sort, limit)

    @tool()
    def links(
        path: str | None = None,
        direction: str = "both",
        depth: int = 1,
        unresolved: bool = False,
    ) -> dict[str, Any]:
        """Follow wikilinks from a page (direction: out, back, or both; depth 1-3), or pass
        unresolved=true for a vault-wide broken-link report."""
        return state.links(path, direction, depth, unresolved)

    @tool()
    def create(
        type: str,
        title: str,
        epic: str | None = None,
        area: str | None = None,
        task_id: str | None = None,
        frontmatter: dict[str, Any] | None = None,
        body: str | None = None,
        path: str | None = None,
    ) -> dict[str, Any]:
        """Create a page from its template in the active vault. Type decides destination:
        epic -> work/<epic>/<epic>.md; spec/plan -> work/<epic>/design/; task -> work/<epic>/tasks/
        or work/_tasks/; note/handover -> work/<epic>/notes|handover/ or work/_inbox/;
        system -> systems/<area>/; reference -> reference/; decision -> decisions/."""
        return state.create(type, title, epic, area, task_id, frontmatter, body, path)

    @tool()
    def update(
        path: str, ops: list[dict[str, Any]], expected_hash: str | None = None
    ) -> dict[str, Any]:
        """Edit a page with atomic all-or-nothing ops: set_frontmatter, replace_section,
        append_section, replace_text (unique match), append. Maintains `updated`.
        Decisions accept only superseded_by; archive/ refuses edits."""
        return state.update(path, ops, expected_hash)

    @tool()
    def move(
        path: str,
        to: str,
        expected_hash: str | None = None,
        rewrite_links: bool = True,
    ) -> dict[str, Any]:
        """Move/rename a page (rewriting wikilinks) or archive a finished epic folder
        work/<epic> with to="archive"."""
        return state.move(path, to, expected_hash, rewrite_links)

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
        return state.audit(
            graph_only=graph_only,
            only_sources=only_sources,
            full=full,
            write=write,
            fetch=fetch,
        )

    @tool()
    def refresh_queue(
        only_sources: list[str] | None = None,
        full: bool = False,
        fetch: bool = False,
    ) -> dict[str, Any]:
        """Return the bounded agent refresh work queue for systems/ and reference/ pages
        showing source_paths, tracked_ref, last_validated_commit, target_commit, and changed files."""
        return state.refresh_queue(only_sources=only_sources, full=full, fetch=fetch)

    @tool()
    def diagram_guide() -> dict[str, Any]:
        """How to write an Excalidraw diagram: where the files go, the module format, ready-made
        layouts, colors, and a working example. Call this before creating or changing one."""
        return state.diagram_guide()

    @tool()
    def diagram_list() -> dict[str, Any]:
        """List Excalidraw diagram sets, frame modules, and existing .excalidraw.md outputs
        in the active project vault. To write one, call diagram_guide first."""
        return state.diagram_list()

    @tool()
    def diagram_check(
        name: str | None = None,
        modules: list[str] | None = None,
        font_scale: float = 1.6,
    ) -> dict[str, Any]:
        """Validate Excalidraw diagram layout (grown boxes, overlapping shapes, elements outside
        frames, arrows through boxes, text sticking out of boxes) without writing files."""
        return state.diagram_check(name=name, modules=modules, font_scale=font_scale)

    @tool()
    def diagram_build(
        name: str | None = None,
        font_scale: float = 1.6,
    ) -> dict[str, Any]:
        """Build one or all Excalidraw diagrams into the vault's Excalidraw/ folder with
        stable element IDs. Refuses to write if layout problems exist."""
        return state.diagram_build(name=name, font_scale=font_scale)

    @tool()
    def diagram_render(
        target: str,
        out_path: str | None = None,
        width: int | None = None,
        height: int | None = None,
        font_scale: float = 1.6,
    ) -> dict[str, Any]:
        """Render a diagram drawing or frame module to PNG using headless Chrome/Chromium
        for visual inspection. Shows the whole drawing, scaled down to fit width and height if given."""
        return state.diagram_render(
            target=target,
            out_path=out_path,
            width=width,
            height=height,
            font_scale=font_scale,
        )

    @tool()
    def runtime_manifest() -> dict[str, Any]:
        """Read the active project's _meta/runtime.yaml manifest, validation errors, and
        local shared env readiness (read-only; runtime services are managed via `dusk run` CLI)."""
        return state.runtime_manifest()

    @tool()
    def runtime_status() -> dict[str, Any]:
        """Inspect live local runtime status for the active project: infra, services,
        ports, PIDs, active git worktrees/branches, and shared env status (read-only)."""
        return state.runtime_status()

    @tool()
    def runtime_logs(
        service: str,
        lines: int = 150,
        search: str | None = None,
    ) -> dict[str, Any]:
        """Read recent log lines (optionally filtered by substring) from a running or stopped
        project service (or 'infra') to debug errors and inspect stack traces."""
        return state.runtime_logs(service=service, lines=lines, search=search)

    return server
