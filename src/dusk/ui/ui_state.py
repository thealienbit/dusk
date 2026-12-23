"""Screen state the web UI restores between visits, kept in Dusk's database.

Browser storage is separate for every address (`localhost` and `127.0.0.1` differ), so the
UI keeps this state on the server instead: the `ui_state` table of `<DUSK_HOME>/dusk.db`,
with scope '' for state shared by all projects ("agent_panel") and a project slug for one
project's state ("code", "agent"). A PUT replaces one section.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from sqlalchemy import select

from dusk.common.errors import DuskError
from dusk.db import now_iso, session, transaction
from dusk.db.models import UiState

MAX_SECTION_BYTES = 256 * 1024
GLOBAL_SCOPE = ""


def _is_str_map(value: Any, item_check: Callable[[Any], bool]) -> bool:
    return isinstance(value, dict) and all(
        isinstance(k, str) and item_check(v) for k, v in value.items()
    )


def _is_str(value: Any) -> bool:
    return isinstance(value, str)


def _is_str_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _is_width(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= 10_000


# Section name -> {field: check}. Every field is optional; unknown fields are refused.
GLOBAL_SECTIONS: dict[str, dict[str, Callable[[Any], bool]]] = {
    "agent_panel": {
        "open": lambda v: isinstance(v, bool),
        "width": _is_width,
    },
}

PROJECT_SECTIONS: dict[str, dict[str, Callable[[Any], bool]]] = {
    "code": {
        "repo": _is_str,
        "worktreeByRepo": lambda v: _is_str_map(v, _is_str),
        "fileByWorktree": lambda v: _is_str_map(v, _is_str),
        "expandedByWorktree": lambda v: _is_str_map(v, _is_str_list),
        "sidebarTab": lambda v: v in ("files", "changes"),
        "diffBase": lambda v: v in ("HEAD", "tracked"),
        "viewMode": lambda v: v in ("code", "diff"),
    },
    "agent": {
        # The saved session record of the active tab; tab ids change when Dusk restarts.
        "active_record": lambda v: v is None or isinstance(v, str),
    },
}


def _validate(
    sections: dict[str, dict[str, Callable[[Any], bool]]], section: str, value: Any
) -> dict[str, Any]:
    fields = sections.get(section)
    if fields is None:
        raise DuskError(f"Unknown UI state section '{section}'")
    if not isinstance(value, dict):
        raise DuskError(f"UI state '{section}' must be an object")
    for key, item in value.items():
        check = fields.get(key)
        if check is None:
            raise DuskError(f"Unknown field '{key}' in UI state '{section}'")
        if not check(item):
            raise DuskError(f"Invalid value for '{key}' in UI state '{section}'")
    if len(json.dumps(value)) > MAX_SECTION_BYTES:
        raise DuskError(f"UI state '{section}' is larger than {MAX_SECTION_BYTES // 1024} KB")
    return value


def _load(scope: str, sections: dict[str, dict[str, Callable[[Any], bool]]]) -> dict[str, Any]:
    """Every known section that is stored and still valid; anything else is ignored."""
    with session() as s:
        rows = s.scalars(select(UiState).where(UiState.scope == scope)).all()
    result: dict[str, Any] = {}
    for row in rows:
        if row.section not in sections:
            continue
        try:
            result[row.section] = _validate(sections, row.section, json.loads(row.value))
        except (DuskError, ValueError):
            pass
    return result


def _save(
    scope: str,
    sections: dict[str, dict[str, Callable[[Any], bool]]],
    section: str,
    value: Any,
) -> dict[str, Any]:
    clean = _validate(sections, section, value)
    with transaction() as s:
        s.merge(UiState(scope=scope, section=section, value=json.dumps(clean), updated_at=now_iso()))
    return clean


def load_global_state() -> dict[str, Any]:
    return _load(GLOBAL_SCOPE, GLOBAL_SECTIONS)


def save_global_state(section: str, value: Any) -> dict[str, Any]:
    return _save(GLOBAL_SCOPE, GLOBAL_SECTIONS, section, value)


def load_project_state(slug: str) -> dict[str, Any]:
    return _load(slug, PROJECT_SECTIONS)


def save_project_state(slug: str, section: str, value: Any) -> dict[str, Any]:
    return _save(slug, PROJECT_SECTIONS, section, value)
