"""The API of the Autonomous agents page. Agents are created in a chat, over MCP."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from dusk.background_agents import store
from dusk.background_agents.store import AgentConfig, StaleAgentError
from dusk.common.errors import DuskError
from dusk.registry import ProjectEntry
from dusk.ui.terminal import folder_label


class AgentEdit(BaseModel):
    """The settings to change, and the version the user was editing."""

    version: int
    name: str | None = None
    description: str | None = None
    instructions: str | None = None
    cli: str | None = None
    folder: str | None = None


def background_agents_router(get_project: Callable[[str], ProjectEntry]) -> APIRouter:
    router = APIRouter(prefix="/api/projects/{slug}/agents")

    @router.get("")
    def list_agents(slug: str) -> dict[str, Any]:
        return _agents(get_project(slug))

    @router.put("/{agent_id}")
    def update_agent(slug: str, agent_id: int, edit: AgentEdit) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            store.update_agent(
                entry,
                agent_id,
                edit.version,
                new_name=edit.name,
                description=edit.description,
                instructions=edit.instructions,
                cli=edit.cli,
                folder=edit.folder,
            )
        return _agents(entry)

    @router.delete("/{agent_id}")
    def delete_agent(slug: str, agent_id: int) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            store.delete_agent(entry, agent_id)
        return _agents(entry)

    return router


@contextmanager
def _errors() -> Iterator[None]:
    """Turn Dusk's errors into responses the page can tell apart."""
    try:
        yield
    except StaleAgentError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except DuskError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


def _agents(entry: ProjectEntry) -> dict[str, Any]:
    """What the page shows. Every change answers with it, so the page never shows an old state."""
    return {"agents": [_agent(entry, agent) for agent in store.list_agents(entry)]}


def _agent(entry: ProjectEntry, agent: AgentConfig) -> dict[str, Any]:
    return {
        **asdict(agent),
        "folder_label": folder_label(entry.slug, agent.folder),
        # A worktree may have been removed since the agent was saved
        "folder_exists": Path(agent.folder).is_dir(),
    }
