"""A project's own state: its active mode and its active agent tab (`project_ui`)."""

from __future__ import annotations

from typing import Any

from dusk.common.errors import DuskError
from dusk.db import session, transaction
from dusk.db.models import AgentSession, ProjectUi
from dusk.db.models.project_ui import MODES
from dusk.ui.state.common import check_object, find_project_id, project_ui


def load_project_state(slug: str) -> dict[str, Any]:
    with session() as s:
        project_id = find_project_id(s, slug)
        row = s.get(ProjectUi, project_id) if project_id is not None else None
        return {
            "mode": row.active_mode if row else None,
            "active_agent_session": row.active_agent_session_id if row else None,
        }


def save_project_state(slug: str, value: Any) -> dict[str, Any]:
    """Change the mode or the active agent tab; a field not sent keeps its value."""
    check_object(value, "project state", {"mode", "active_agent_session"})
    if "mode" in value and value["mode"] is not None and value["mode"] not in MODES:
        raise DuskError(f"mode must be one of {', '.join(MODES)}")
    record = value.get("active_agent_session")
    if record is not None and not isinstance(record, str):
        raise DuskError("active_agent_session must be a session record id or null")
    with transaction() as s:
        row = project_ui(s, slug)
        if "mode" in value:
            row.active_mode = value["mode"]
        if "active_agent_session" in value:
            # A record of another project, or one deleted meanwhile, is not remembered.
            known = record is not None and s.get(AgentSession, record)
            row.active_agent_session_id = record if known and known.project_id == row.project_id else None
        return {"mode": row.active_mode, "active_agent_session": row.active_agent_session_id}
