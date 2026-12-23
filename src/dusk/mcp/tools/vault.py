"""Find, read and change pages in the selected project's vault."""

from __future__ import annotations

from typing import Any

from dusk.mcp.session import DuskSession
from dusk.mcp.tools import ToolDecorator


def register(tool: ToolDecorator, session: DuskSession) -> None:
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
        _, vault = session.require_active()
        return vault.list(path, recursive, type, limit, cursor)

    @tool()
    def read(path: str, section: str | None = None) -> dict[str, Any]:
        """Read a page: parsed frontmatter, body (or one section by heading path "A::B"),
        outgoing links, unresolved links, and a `hash` to pass to update/move."""
        _, vault = session.require_active()
        return vault.read(path, section)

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
        _, vault = session.require_active()
        return vault.search(query, scope, zone, path_prefix, tag, limit)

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
        _, vault = session.require_active()
        return vault.query(where, zone, type, stale, fields, sort, limit)

    @tool()
    def links(
        path: str | None = None,
        direction: str = "both",
        depth: int = 1,
        unresolved: bool = False,
    ) -> dict[str, Any]:
        """Follow wikilinks from a page (direction: out, back, or both; depth 1-3), or pass
        unresolved=true for a vault-wide broken-link report."""
        _, vault = session.require_active()
        return vault.links(path, direction, depth, unresolved)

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
        _, vault = session.require_active()
        return vault.create(type, title, epic, area, task_id, frontmatter, body, path)

    @tool()
    def update(
        path: str, ops: list[dict[str, Any]], expected_hash: str | None = None
    ) -> dict[str, Any]:
        """Edit a page with atomic all-or-nothing ops: set_frontmatter, replace_section,
        append_section, replace_text (unique match), append. Maintains `updated`.
        Decisions accept only superseded_by; archive/ refuses edits."""
        _, vault = session.require_active()
        return vault.update(path, ops, expected_hash)

    @tool()
    def move(
        path: str,
        to: str,
        expected_hash: str | None = None,
        rewrite_links: bool = True,
    ) -> dict[str, Any]:
        """Move/rename a page (rewriting wikilinks) or archive a finished epic folder
        work/<epic> with to="archive"."""
        _, vault = session.require_active()
        return vault.move(path, to, expected_hash, rewrite_links)
