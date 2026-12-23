"""Helpers shared by the state modules."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from dusk.common.errors import DuskError
from dusk.db.models import Project, ProjectUi

MAX_BODY_BYTES = 256 * 1024
MAX_TEXT = 4096


def project_ui(s: Session, slug: str) -> ProjectUi:
    """The project's `project_ui` row, created if the project has none yet."""
    project_id = s.scalar(select(Project.id).where(Project.slug == slug))
    if project_id is None:
        raise DuskError(f"project {slug!r} is not registered")
    row = s.get(ProjectUi, project_id)
    if row is None:
        row = ProjectUi(project_id=project_id)
        s.add(row)
        s.flush()
    return row


def find_project_id(s: Session, slug: str) -> int | None:
    return s.scalar(select(Project.id).where(Project.slug == slug))


def check_object(value: Any, what: str, fields: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise DuskError(f"{what} must be an object")
    unknown = set(value) - fields
    if unknown:
        raise DuskError(f"Unknown field(s) in {what}: {', '.join(sorted(unknown))}")
    if len(json.dumps(value)) > MAX_BODY_BYTES:
        raise DuskError(f"{what} is larger than {MAX_BODY_BYTES // 1024} KB")
    return value


def check_text(value: Any, what: str, *, optional: bool = True) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise DuskError(f"Invalid value for {what}")
    return value
