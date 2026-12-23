"""Dusk-wide layout: the agent panel and the side panel, columns of the `app_ui` table."""

from __future__ import annotations

from typing import Any, Callable

from dusk.common.errors import DuskError
from dusk.db import session, transaction
from dusk.db.models import AppUi


def _is_width(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= 10_000


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


# Section -> field -> (app_ui column, check). Every field is optional; unknown ones are refused.
SECTIONS: dict[str, dict[str, tuple[str, Callable[[Any], bool]]]] = {
    "agent_panel": {
        "open": ("agent_panel_open", _is_bool),
        "width": ("agent_panel_width", _is_width),
    },
    "side_panel": {
        "width": ("side_panel_width", _is_width),
        "collapsed": ("side_panel_collapsed", _is_bool),
    },
}


def load_layout() -> dict[str, Any]:
    """Each section that has been saved; a field never saved is left out."""
    with session() as s:
        row = s.get(AppUi, 1)
        result: dict[str, Any] = {}
        for section, fields in SECTIONS.items():
            values = {
                field: getattr(row, column)
                for field, (column, _) in fields.items()
                if row is not None and getattr(row, column) is not None
            }
            if values:
                result[section] = values
        return result


def save_layout(section: str, value: Any) -> dict[str, Any]:
    """Replace one section: a field left out is cleared."""
    fields = SECTIONS.get(section)
    if fields is None:
        raise DuskError(f"Unknown UI state section '{section}'")
    if not isinstance(value, dict):
        raise DuskError(f"UI state '{section}' must be an object")
    for key, item in value.items():
        if key not in fields:
            raise DuskError(f"Unknown field '{key}' in UI state '{section}'")
        if not fields[key][1](item):
            raise DuskError(f"Invalid value for '{key}' in UI state '{section}'")
    with transaction() as s:
        row = s.get(AppUi, 1)
        if row is None:
            row = AppUi(id=1)
            s.add(row)
        for field, (column, _) in fields.items():
            setattr(row, column, value.get(field))
    return value
