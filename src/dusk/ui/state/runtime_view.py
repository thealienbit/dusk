"""Runtime mode: the selected log and the log filter (`runtime_view_state`)."""

from __future__ import annotations

from typing import Any

from dusk.db import session, transaction
from dusk.db.models import RuntimeViewState
from dusk.ui.state.common import check_object, check_text, find_project_id, project_ui


def load_runtime_view(slug: str) -> dict[str, Any]:
    with session() as s:
        project_id = find_project_id(s, slug)
        row = s.get(RuntimeViewState, project_id) if project_id is not None else None
        return {
            "selected_log": row.selected_log if row else None,
            "filter": row.log_filter if row else None,
        }


def save_runtime_view(slug: str, value: Any) -> dict[str, Any]:
    """Replace the selected log (a service name or "infra") and the filter."""
    check_object(value, "runtime view", {"selected_log", "filter"})
    selected = check_text(value.get("selected_log"), "selected_log") or None
    log_filter = check_text(value.get("filter"), "filter") or None
    with transaction() as s:
        ui = project_ui(s, slug)
        row = s.get(RuntimeViewState, ui.project_id)
        if row is None:
            row = RuntimeViewState(project_id=ui.project_id)
            s.add(row)
        row.selected_log = selected
        row.log_filter = log_filter
    return {"selected_log": selected, "filter": log_filter}
