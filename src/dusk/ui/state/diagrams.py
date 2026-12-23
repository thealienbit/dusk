"""Diagrams mode: the drawing open in each project (`diagrams_state`)."""

from __future__ import annotations

from typing import Any

from dusk.db import session, transaction
from dusk.db.models import DiagramsState
from dusk.ui.state.common import check_object, check_text, find_project_id, project_ui


def load_diagrams_state(slug: str) -> dict[str, Any]:
    with session() as s:
        project_id = find_project_id(s, slug)
        row = s.get(DiagramsState, project_id) if project_id is not None else None
        return {"open_drawing": row.open_drawing if row else None}


def save_diagrams_state(slug: str, value: Any) -> dict[str, Any]:
    """Replace the open drawing: a vault path, or null when none is open."""
    check_object(value, "diagrams state", {"open_drawing"})
    drawing = check_text(value.get("open_drawing"), "open_drawing") or None
    with transaction() as s:
        ui = project_ui(s, slug)
        row = s.get(DiagramsState, ui.project_id)
        if row is None:
            row = DiagramsState(project_id=ui.project_id)
            s.add(row)
        row.open_drawing = drawing
    return {"open_drawing": drawing}
