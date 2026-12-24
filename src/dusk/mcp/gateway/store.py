"""Which servers the user approved for a project, and their saved tool lists."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from dusk.common.errors import DuskError
from dusk.db import now_iso, session, transaction
from dusk.db.models import McpServer, Project


@dataclass(frozen=True)
class ServerTools:
    """What a server offers: its tools, as it describes them, and its advice on using them."""

    tools: list[dict[str, Any]] = field(default_factory=list)
    instructions: str = ""


@dataclass(frozen=True)
class Approval:
    fingerprint: str
    offers: ServerTools


def load_approvals(project: str) -> dict[str, Approval]:
    with session() as db:
        rows = db.scalars(select(McpServer).join(Project).where(Project.slug == project)).all()
    return {
        row.name: Approval(row.fingerprint, ServerTools(json.loads(row.tools), row.instructions))
        for row in rows
    }


def save_approval(project: str, name: str, fingerprint: str, offers: ServerTools) -> None:
    now = now_iso()
    with transaction() as db:
        project_id = db.scalar(select(Project.id).where(Project.slug == project))
        if project_id is None:
            raise DuskError(f"project {project!r} is not registered")
        db.merge(
            McpServer(
                project_id=project_id,
                name=name,
                fingerprint=fingerprint,
                tools=json.dumps(offers.tools),
                instructions=offers.instructions,
                approved_at=now,
                checked_at=now,
            )
        )


def update_tools(project: str, name: str, fingerprint: str, offers: ServerTools) -> None:
    """Save a newer tool list, unless the approval has been withdrawn or replaced since."""
    with transaction() as db:
        row = _find(db, project, name)
        if row is not None and row.fingerprint == fingerprint:
            row.tools = json.dumps(offers.tools)
            row.instructions = offers.instructions
            row.checked_at = now_iso()


def remove_approval(project: str, name: str) -> None:
    with transaction() as db:
        row = _find(db, project, name)
        if row is not None:
            db.delete(row)


def _find(db: Session, project: str, name: str) -> McpServer | None:
    return db.scalar(select(McpServer).join(Project).where(Project.slug == project, McpServer.name == name))
