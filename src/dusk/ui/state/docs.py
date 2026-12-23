"""Docs mode: the current page and the back and forward history (`docs_state`, `docs_history`)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select

from dusk.common.errors import DuskError
from dusk.db import session, transaction
from dusk.db.models import DocsHistoryEntry, DocsState
from dusk.db.models.docs_state import HISTORY_LIMIT
from dusk.ui.state.common import check_object, check_text, find_project_id, project_ui


def load_docs_state(slug: str) -> dict[str, Any]:
    """The current page, and each stack newest first."""
    with session() as s:
        result: dict[str, Any] = {"current_page": None, "back": [], "forward": []}
        project_id = find_project_id(s, slug)
        if project_id is None:
            return result
        state = s.get(DocsState, project_id)
        result["current_page"] = state.current_page if state else None
        entries = s.scalars(
            select(DocsHistoryEntry)
            .where(DocsHistoryEntry.project_id == project_id)
            .order_by(DocsHistoryEntry.stack, DocsHistoryEntry.position)
        ).all()
        for entry in entries:
            result[entry.stack].append(entry.page)
        return result


def _pages(value: Any, what: str) -> list[str]:
    if not isinstance(value, list):
        raise DuskError(f"{what} must be a list of pages")
    pages = [check_text(page, what, optional=False) for page in value]
    if any(not page for page in pages):
        raise DuskError(f"{what} has an empty page")
    # Newest first; anything past the limit is the oldest and is dropped.
    return [page for page in pages if page][:HISTORY_LIMIT]


def save_docs_state(slug: str, value: Any) -> dict[str, Any]:
    """Replace the current page and both stacks."""
    check_object(value, "docs state", {"current_page", "back", "forward"})
    current = check_text(value.get("current_page"), "current_page")
    stacks = {name: _pages(value.get(name, []), name) for name in ("back", "forward")}
    with transaction() as s:
        ui = project_ui(s, slug)
        state = s.get(DocsState, ui.project_id)
        if state is None:
            state = DocsState(project_id=ui.project_id)
            s.add(state)
        state.current_page = current or None
        s.execute(delete(DocsHistoryEntry).where(DocsHistoryEntry.project_id == ui.project_id))
        for name, pages in stacks.items():
            for position, page in enumerate(pages):
                s.add(DocsHistoryEntry(project_id=ui.project_id, stack=name, position=position, page=page))
    return {"current_page": current or None, **stacks}
