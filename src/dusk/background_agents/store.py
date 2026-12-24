"""Saves, lists and changes a project's background agents, and checks their settings."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from dusk.agent_clis import PRESETS
from dusk.background_agents.predefined import PREDEFINED
from dusk.common.errors import DuskError
from dusk.db import now_iso, session, transaction
from dusk.db.models import BackgroundAgent, Project, ProjectSource
from dusk.project_folders import resolve_project_cwd_source
from dusk.registry import ProjectEntry
from dusk.settings import load_settings


class StaleAgentError(DuskError):
    """Someone else changed an agent while it was being edited."""


@dataclass(frozen=True)
class AgentConfig:
    id: int
    name: str
    description: str
    instructions: str
    cli: str
    folder: str
    version: int
    updated_at: str
    # It comes with Dusk, and has Dusk's instructions unless the user edited them
    predefined: bool
    edited: bool


def list_agents(entry: ProjectEntry) -> list[AgentConfig]:
    """The project's agents. The ones that come with Dusk are added the first time."""
    with session() as s:
        rows = _rows(s, entry.slug)
    if PREDEFINED.keys() - {row.predefined for row in rows}:
        _add_predefined(entry)
        with session() as s:
            rows = _rows(s, entry.slug)
    return [_config(row) for row in rows]


def _add_predefined(entry: ProjectEntry) -> None:
    """They start with the user's default CLI and the project's first repository."""
    clis = [preset.id for preset in PRESETS if not preset.is_shell]
    default = load_settings()["defaults"]["agent_preset"]
    cli = default if default in clis else clis[0]
    source, folder = next(
        ((name, path) for name, path in entry.sources.items() if path.is_dir()), (None, entry.vault_path)
    )
    now = now_iso()
    with transaction() as s:
        project_id = s.scalar(select(Project.id).where(Project.slug == entry.slug))
        if project_id is None:
            return
        rows = _rows(s, entry.slug)
        known = {row.predefined for row in rows}
        for agent in PREDEFINED.values():
            if agent.key in known:
                continue
            s.add(
                BackgroundAgent(
                    project_id=project_id,
                    source_id=_source_id(s, project_id, source),
                    name=f"{agent.name} (Dusk)" if _named(rows, agent.name) else agent.name,
                    description=agent.description,
                    instructions="",
                    preset=cli,
                    cwd=str(folder),
                    version=1,
                    created_at=now,
                    updated_at=now,
                    predefined=agent.key,
                )
            )


def get_agent(entry: ProjectEntry, agent_id: int) -> AgentConfig:
    with session() as s:
        return _config(_find(s, entry.slug, agent_id))


def create_agent(
    entry: ProjectEntry, *, name: str, description: str, instructions: str, cli: str, folder: str
) -> AgentConfig:
    name = _clean_name(name)
    instructions = _clean_instructions(instructions)
    cli = _check_cli(cli)
    # Checked before the transaction: it runs git, and should not hold the write lock.
    path, source = _check_folder(entry, folder)
    now = now_iso()
    with transaction() as s:
        project_id = s.scalar(select(Project.id).where(Project.slug == entry.slug))
        if project_id is None:
            raise DuskError(f"project {entry.slug!r} is not registered")
        _check_name_is_free(s, entry.slug, name)
        row = BackgroundAgent(
            project_id=project_id,
            source_id=_source_id(s, project_id, source),
            name=name,
            description=description.strip(),
            instructions=instructions,
            preset=cli,
            cwd=str(path),
            version=1,
            created_at=now,
            updated_at=now,
        )
        s.add(row)
        s.flush()  # gives it its id
        return _config(row)


def update_agent(
    entry: ProjectEntry,
    which: int | str,
    version: int,
    *,
    new_name: str | None = None,
    description: str | None = None,
    instructions: str | None = None,
    cli: str | None = None,
    folder: str | None = None,
) -> AgentConfig:
    """Change the given settings of an agent, found by its id or name. `version` is the one the
    caller saw."""
    if all(value is None for value in (new_name, description, instructions, cli, folder)):
        raise DuskError("Nothing to change: give at least one setting")
    new_name = None if new_name is None else _clean_name(new_name)
    instructions = None if instructions is None else _clean_instructions(instructions)
    cli = None if cli is None else _check_cli(cli)
    place = None if folder is None else _check_folder(entry, folder)
    with transaction() as s:
        row = _find(s, entry.slug, which)
        if row.version != version:
            raise StaleAgentError(
                f"'{row.name}' was changed since you read it: it is at version {row.version}, not {version}. "
                "Read it again before you change it"
            )
        if new_name is not None:
            _check_name_is_free(s, entry.slug, new_name, except_for=row)
            row.name = new_name
        if description is not None:
            row.description = description.strip()
        if instructions is not None:
            own = PREDEFINED.get(row.predefined or "")
            row.instructions = "" if own and instructions == own.instructions else instructions
        if cli is not None:
            row.preset = cli
        if place is not None:
            path, source = place
            row.cwd = str(path)
            row.source_id = _source_id(s, row.project_id, source)
        row.version += 1
        row.updated_at = now_iso()
        return _config(row)


def reset_instructions(entry: ProjectEntry, agent_id: int, version: int) -> AgentConfig:
    """Give a predefined agent Dusk's instructions again."""
    own = PREDEFINED.get(_predefined_key(entry, agent_id) or "")
    if own is None:
        raise DuskError("Only an agent that comes with Dusk can get Dusk's instructions")
    return update_agent(entry, agent_id, version, instructions=own.instructions)


def delete_agent(entry: ProjectEntry, agent_id: int) -> None:
    check_can_delete(entry, agent_id)
    with transaction() as s:
        s.delete(_find(s, entry.slug, agent_id))


def check_can_delete(entry: ProjectEntry, agent_id: int) -> None:
    if _predefined_key(entry, agent_id):
        raise DuskError("This agent comes with Dusk, so it can't be deleted")


def _predefined_key(entry: ProjectEntry, agent_id: int) -> str | None:
    with session() as s:
        return _find(s, entry.slug, agent_id).predefined


def _config(row: BackgroundAgent) -> AgentConfig:
    own = PREDEFINED.get(row.predefined or "")
    return AgentConfig(
        id=row.id,
        name=row.name,
        description=row.description,
        instructions=row.instructions or (own.instructions if own else ""),
        cli=row.preset,
        folder=row.cwd,
        version=row.version,
        updated_at=row.updated_at,
        predefined=own is not None,
        edited=bool(own and row.instructions),
    )


def _rows(s: Session, slug: str) -> list[BackgroundAgent]:
    query = select(BackgroundAgent).join(Project).where(Project.slug == slug)
    return sorted(s.scalars(query), key=lambda row: row.name.casefold())


def _named(rows: list[BackgroundAgent], name: str) -> BackgroundAgent | None:
    """Names that differ only in case would look like the same agent."""
    wanted = " ".join(name.split()).casefold()
    return next((row for row in rows if row.name.casefold() == wanted), None)


def _find(s: Session, slug: str, which: int | str) -> BackgroundAgent:
    """An agent of this project, by its id or name."""
    rows = _rows(s, slug)
    if isinstance(which, int):
        row = next((row for row in rows if row.id == which), None)
        if row is None:
            raise DuskError("This agent no longer exists")
        return row
    row = _named(rows, which)
    if row is None:
        known = ", ".join(f"'{row.name}'" for row in rows) or "none"
        raise DuskError(f"Project '{slug}' has no agent named '{which}'. Its agents: {known}")
    return row


def _check_name_is_free(
    s: Session, slug: str, name: str, except_for: BackgroundAgent | None = None
) -> None:
    taken = _named(_rows(s, slug), name)
    if taken is not None and taken is not except_for:
        raise DuskError(f"Project '{slug}' already has an agent named '{taken.name}'. Choose another name")


def _clean_name(name: str) -> str:
    cleaned = " ".join(name.split())
    if not cleaned:
        raise DuskError("The agent needs a name")
    return cleaned


def _clean_instructions(instructions: str) -> str:
    cleaned = instructions.strip()
    if not cleaned:
        raise DuskError("The agent needs instructions")
    return cleaned


def _check_cli(cli: str) -> str:
    known = [preset.id for preset in PRESETS if not preset.is_shell]
    if cli not in known:
        raise DuskError(f"Unknown agent CLI '{cli}'. Choose one of: {', '.join(known)}")
    return cli


def _check_folder(entry: ProjectEntry, folder: str) -> tuple[Path, str | None]:
    """The folder's path, and the source it belongs to (None: the vault)."""
    if not folder.strip():
        raise DuskError("The agent needs a folder: a repository's name, 'vault', or a path in the project")
    path, _, source = resolve_project_cwd_source(entry, folder)
    if not path.is_dir():
        raise DuskError(f"The folder '{path}' does not exist")
    return path, source


def _source_id(s: Session, project_id: int, source: str | None) -> int | None:
    if source is None:
        return None
    return s.scalar(
        select(ProjectSource.id).where(ProjectSource.project_id == project_id, ProjectSource.name == source)
    )
