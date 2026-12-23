"""What Dusk records about each service: the worktree it ran from and the process it started.

Kept in the `runtime_services` table of Dusk's database. Versions before it kept them in
`runtime/<project>/state.json` and `runtime/<project>/pids/<service>.pid`, which the database
imported once (migration 0006).
"""

from __future__ import annotations

import time
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from dusk.common.errors import DuskError
from dusk.db import session, transaction
from dusk.db.models import Project, ProjectSource, RuntimeService


def _project_id(s: Session, slug: str) -> int | None:
    return s.scalar(select(Project.id).where(Project.slug == slug))


def _row(s: Session, slug: str, service: str) -> RuntimeService:
    """The service's row, created if it has none; the project must be registered."""
    project_id = _project_id(s, slug)
    if project_id is None:
        raise DuskError(f"project {slug!r} is not registered")
    row = s.get(RuntimeService, (project_id, service))
    if row is None:
        row = RuntimeService(project_id=project_id, service=service)
        s.add(row)
    return row


def _source_id(s: Session, project_id: int, source: str | None) -> int | None:
    if not source:
        return None
    return s.scalar(
        select(ProjectSource.id).where(ProjectSource.project_id == project_id, ProjectSource.name == source)
    )


def saved_worktree_path(slug: str, service: str) -> str | None:
    with session() as s:
        project_id = _project_id(s, slug)
        row = s.get(RuntimeService, (project_id, service)) if project_id is not None else None
        return row.worktree_path if row else None


def record_pid(
    slug: str,
    service: str,
    pid: int,
    *,
    recorded_at: float | None = None,
    worktree: Path | None = None,
    source: str | None = None,
) -> None:
    """Record the process Dusk started, and with `worktree`, where it runs, in one change."""
    with transaction() as s:
        row = _row(s, slug, service)
        row.pid = pid
        row.pid_recorded_at = time.time() if recorded_at is None else recorded_at
        if worktree is not None:
            row.worktree_path = str(worktree.resolve())
            row.source_id = _source_id(s, row.project_id, source)


def read_pid(slug: str, service: str) -> tuple[int, float] | None:
    """The recorded process ID and when it was recorded, if Dusk started the service."""
    with session() as s:
        project_id = _project_id(s, slug)
        row = s.get(RuntimeService, (project_id, service)) if project_id is not None else None
        if row is None or row.pid is None:
            return None
        return row.pid, row.pid_recorded_at or 0.0


def clear_pid(slug: str, service: str) -> None:
    with transaction() as s:
        project_id = _project_id(s, slug)
        if project_id is not None:
            s.execute(
                update(RuntimeService)
                .where(RuntimeService.project_id == project_id, RuntimeService.service == service)
                .values(pid=None, pid_recorded_at=None)
            )


def services_with_pids(slug: str) -> list[str]:
    with session() as s:
        project_id = _project_id(s, slug)
        if project_id is None:
            return []
        return list(
            s.scalars(
                select(RuntimeService.service)
                .where(RuntimeService.project_id == project_id, RuntimeService.pid.is_not(None))
                .order_by(RuntimeService.service)
            )
        )


def all_pids() -> list[tuple[str, str, int, float]]:
    """(project, service, pid, recorded at) for every service of every project with a PID."""
    with session() as s:
        rows = s.execute(
            select(Project.slug, RuntimeService.service, RuntimeService.pid, RuntimeService.pid_recorded_at)
            .join(Project, Project.id == RuntimeService.project_id)
            .where(RuntimeService.pid.is_not(None))
            .order_by(Project.slug, RuntimeService.service)
        ).all()
        return [(slug, service, pid, recorded or 0.0) for slug, service, pid, recorded in rows]
