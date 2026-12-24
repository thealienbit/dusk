"""The projects Dusk knows and their source repositories, kept in Dusk's database.

The `projects` and `project_sources` tables of `<DUSK_HOME>/dusk.db`. Versions before the
database kept them in `registry.json`, which the database imported once (migration 0003).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from dusk.common.errors import DuskError
from dusk.common.git import SourceSpec
from dusk.common.text import slugify
from dusk.common.worktrees import detect_linked_worktree, ensure_main_repo_source
from dusk.constants import agent_guide_path, agent_log_path
from dusk.db import db_path, session, transaction
from dusk.db.models import AgentSession, Project, ProjectSource
from dusk.vault.vault import Vault


class RegistryError(DuskError):
    """Raised on invalid project registry operations."""


@dataclasses.dataclass
class ProjectEntry:
    slug: str
    name: str
    vault_path: Path
    source_configs: dict[str, SourceSpec] = dataclasses.field(default_factory=dict)
    created_at: str = dataclasses.field(default_factory=lambda: dt.date.today().isoformat())

    @property
    def sources(self) -> dict[str, Path]:
        """Backward-compatible map of repo_name -> Path."""
        return {k: spec.path for k, spec in self.source_configs.items()}

    def public_dict(self, active: bool = False) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "name": self.name,
            "vault_path": str(self.vault_path),
            "vault_exists": self.vault_path.is_dir(),
            "sources": {k: str(spec.path) for k, spec in sorted(self.source_configs.items())},
            "source_details": {
                k: {
                    "path": str(spec.path),
                    "branch": spec.branch,
                    "remote": spec.remote,
                }
                for k, spec in sorted(self.source_configs.items())
            },
            "created_at": self.created_at,
            "active": active,
        }

    def open_vault(self) -> Vault:
        if not self.vault_path.is_dir():
            raise RegistryError(f"vault directory for {self.slug!r} does not exist: {self.vault_path}")
        return Vault(self.vault_path, self.source_configs)


class Registry:
    """Projects and their sources, in the database of the <DUSK_HOME> current when created."""

    def __init__(self) -> None:
        self.db_path = db_path()

    # --- reading -----------------------------------------------------------------

    def list_projects(self) -> list[ProjectEntry]:
        with session(self.db_path) as s:
            rows = s.scalars(
                select(Project).options(selectinload(Project.sources)).order_by(Project.slug)
            ).all()
            return [_entry(row) for row in rows]

    def get(self, slug: str) -> ProjectEntry:
        with session(self.db_path) as s:
            return _entry(_project_row(s, slug))

    def exists(self, slug: str) -> bool:
        key = slugify(slug)
        with session(self.db_path) as s:
            return s.scalar(select(Project.id).where(Project.slug == key)) is not None

    # --- changing (each change is one transaction) ------------------------------------

    def upsert(self, entry: ProjectEntry) -> ProjectEntry:
        with transaction(self.db_path) as s:
            row = s.scalar(
                select(Project).options(selectinload(Project.sources)).where(Project.slug == entry.slug)
            )
            if row is None:
                row = Project(slug=entry.slug)
                s.add(row)
            row.name = entry.name
            row.vault_path = str(entry.vault_path)
            row.created_at = entry.created_at
            # Sources are matched by name, so each keeps its id (other tables point at it).
            existing = {source.name: source for source in row.sources}
            for name, spec in entry.source_configs.items():
                source = existing.pop(name, None)
                if source is None:
                    source = ProjectSource(name=name)
                    row.sources.append(source)
                source.path = str(spec.path)
                source.branch = spec.branch
                source.remote = spec.remote
            for source in existing.values():
                row.sources.remove(source)
        return entry

    def remove(self, slug: str) -> ProjectEntry:
        """Unregister a project. The database deletes its sources, screen state and agent
        sessions with it (ON DELETE CASCADE); the sessions' Antigravity logs are deleted here."""
        with transaction(self.db_path) as s:
            row = _project_row(s, slug)
            entry = _entry(row)
            sessions = s.scalars(select(AgentSession.id).where(AgentSession.project_id == row.id)).all()
            s.execute(delete(Project).where(Project.id == row.id))
        for record_id in sessions:
            agent_log_path(record_id).unlink(missing_ok=True)
            agent_guide_path(record_id).unlink(missing_ok=True)
        return entry

    def add_source(
        self,
        slug: str,
        repo_name: str,
        repo_path: Path,
        branch: str = "main",
        remote: str = "origin",
    ) -> ProjectEntry:
        resolved = repo_path.expanduser().resolve()
        if not resolved.is_dir():
            raise RegistryError(f"source path does not exist: {resolved}")
        # Checked before the transaction: it runs git, and should not hold the write lock.
        ensure_main_repo_source(resolved)
        with transaction(self.db_path) as s:
            row = _project_row(s, slug)
            source = next((src for src in row.sources if src.name == repo_name), None)
            if source is None:
                source = ProjectSource(name=repo_name)
                row.sources.append(source)
            source.path = str(resolved)
            source.branch = branch.strip() or "main"
            source.remote = remote.strip() or "origin"
            s.flush()
            return _entry(row)

    def set_source_branch(
        self,
        slug: str,
        repo_name: str,
        branch: str,
        remote: str | None = None,
    ) -> ProjectEntry:
        clean_branch = branch.strip()
        with transaction(self.db_path) as s:
            row = _project_row(s, slug)
            source = _source_row(row, repo_name)
            if not clean_branch:
                raise RegistryError("tracked branch name cannot be empty")
            source.branch = clean_branch
            source.remote = (remote.strip() if remote is not None else source.remote) or "origin"
            s.flush()
            return _entry(row)

    def remove_source(self, slug: str, repo_name: str) -> ProjectEntry:
        with transaction(self.db_path) as s:
            row = _project_row(s, slug)
            row.sources.remove(_source_row(row, repo_name))
            s.flush()
            return _entry(row)

    def match_path(self, target: Path) -> ProjectEntry | None:
        """Find the project whose vault_path or source checkout (or linked worktree) contains target."""
        resolved = target.expanduser().resolve()
        probes = [resolved]
        main_wt = detect_linked_worktree(resolved) if resolved.is_dir() else detect_linked_worktree(resolved.parent)
        if main_wt is not None and main_wt not in probes:
            probes.append(main_wt)

        best: tuple[int, ProjectEntry] | None = None
        for entry in self.list_projects():
            candidates = [entry.vault_path, *entry.sources.values()]
            for probe in probes:
                for candidate in candidates:
                    try:
                        probe.relative_to(candidate)
                    except ValueError:
                        continue
                    depth = len(candidate.parts)
                    if best is None or depth > best[0]:
                        best = (depth, entry)
        return best[1] if best else None


def _entry(row: Project) -> ProjectEntry:
    return ProjectEntry(
        slug=row.slug,
        name=row.name,
        vault_path=Path(row.vault_path),
        source_configs={
            source.name: SourceSpec(path=Path(source.path), branch=source.branch, remote=source.remote)
            for source in row.sources
        },
        created_at=row.created_at,
    )


def _project_row(s: Session, slug: str) -> Project:
    key = slugify(slug)
    row = s.scalar(
        select(Project).options(selectinload(Project.sources)).where(Project.slug == key)
    )
    if row is None:
        available = s.scalars(select(Project.slug).order_by(Project.slug)).all()
        hint = f"available: {', '.join(available)}" if available else "no projects registered yet"
        raise RegistryError(f"project {slug!r} is not registered ({hint})")
    return row


def _source_row(row: Project, repo_name: str) -> ProjectSource:
    for source in row.sources:
        if source.name == repo_name:
            return source
    raise RegistryError(f"source {repo_name!r} is not registered on project {row.slug!r}")
