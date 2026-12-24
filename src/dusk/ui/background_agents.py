"""The API of the Autonomous agents page: edits agents and runs them.

Agents are created in a chat, over MCP.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from dusk.background_agents import runs, store
from dusk.background_agents.store import AgentConfig, StaleAgentError
from dusk.common.errors import DuskError
from dusk.registry import ProjectEntry
from dusk.ui.terminal import TerminalManager, delete_agent_session_record, folder_label


class AgentEdit(BaseModel):
    """The settings to change, and the version the user was editing."""

    version: int
    name: str | None = None
    description: str | None = None
    instructions: str | None = None
    cli: str | None = None
    folder: str | None = None


class AgentVersion(BaseModel):
    version: int


def background_agents_router(
    get_project: Callable[[str], ProjectEntry], terminals: TerminalManager
) -> APIRouter:
    router = APIRouter(prefix="/api/projects/{slug}/agents")

    @router.get("")
    def list_agents(slug: str) -> dict[str, Any]:
        return _agents(get_project(slug), terminals)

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
        return _agents(entry, terminals)

    @router.post("/{agent_id}/reset")
    def reset_instructions(slug: str, agent_id: int, seen: AgentVersion) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            store.reset_instructions(entry, agent_id, seen.version)
        return _agents(entry, terminals)

    @router.get("/{agent_id}/runs")
    def list_runs(slug: str, agent_id: int) -> dict[str, Any]:
        entry = get_project(slug)
        return {"runs": [_run(entry, run, terminals) for run in runs.agent_runs(entry.slug, agent_id)]}

    @router.delete("/{agent_id}")
    def delete_agent(slug: str, agent_id: int) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            agent = store.get_agent(entry, agent_id)
            store.check_can_delete(entry, agent_id)
            _refuse_if_running(entry, agent, terminals)
            for session_id in runs.session_ids(agent_id):
                _forget_terminal(entry, session_id, terminals)
                delete_agent_session_record(entry.slug, session_id)
            store.delete_agent(entry, agent_id)
        return _agents(entry, terminals)

    # These start and stop terminals, which belong to the event loop, so they are async.

    @router.post("/{agent_id}/run")
    async def run_agent(slug: str, agent_id: int) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            agent = store.get_agent(entry, agent_id)
            last = runs.latest_runs(entry.slug).get(agent_id)
            # A finished agent's session is still open, but there is nothing left to stop
            if not (last and last.status == "done"):
                _refuse_if_running(entry, agent, terminals)
            _check_folder(agent)
            session = terminals.create_session(
                entry, preset_id=agent.cli, cwd=agent.folder, name=agent.name, task=agent.instructions
            )
            runs.start_run(agent_id, str(session.record_id))
            if last and (old := terminals.run_session(entry.slug, last.session_id)):
                if old.alive:
                    await terminals.stop_run(old)
                terminals.close_session(entry.slug, old.id)
        return _agents(entry, terminals)

    @router.post("/{agent_id}/stop")
    async def stop_agent(slug: str, agent_id: int) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            agent = store.get_agent(entry, agent_id)
            last = runs.latest_runs(entry.slug).get(agent_id)
            session = terminals.run_session(entry.slug, last.session_id) if last else None
            if session is None or not session.alive:
                raise DuskError(f"'{agent.name}' is not running")
            await terminals.stop_run(session)
        return _agents(entry, terminals)

    @router.post("/{agent_id}/resume")
    async def resume_agent(slug: str, agent_id: int) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            agent = store.get_agent(entry, agent_id)
            _refuse_if_running(entry, agent, terminals)
            last = runs.latest_runs(entry.slug).get(agent_id)
            if last is None or not last.resumable:
                raise DuskError(f"The last run of '{agent.name}' can't be resumed")
            ended = terminals.run_session(entry.slug, last.session_id)
            terminals.create_session(entry, resume_record_id=last.session_id)
            runs.continue_run(last.id)
            if ended:
                terminals.close_session(entry.slug, ended.id)
        return _agents(entry, terminals)

    return router


def _refuse_if_running(entry: ProjectEntry, agent: AgentConfig, terminals: TerminalManager) -> None:
    last = runs.latest_runs(entry.slug).get(agent.id)
    session = terminals.run_session(entry.slug, last.session_id) if last else None
    if session and session.alive:
        raise DuskError(f"'{agent.name}' is running. Stop it first.")


def _check_folder(agent: AgentConfig) -> None:
    if not Path(agent.folder).is_dir():
        raise DuskError(f"Its folder no longer exists: {agent.folder}")


def _forget_terminal(entry: ProjectEntry, session_id: str | None, terminals: TerminalManager) -> None:
    if session := terminals.run_session(entry.slug, session_id):
        terminals.close_session(entry.slug, session.id)


@contextmanager
def _errors() -> Iterator[None]:
    """Turn Dusk's errors into responses the page can tell apart."""
    try:
        yield
    except StaleAgentError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except DuskError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


def _agents(entry: ProjectEntry, terminals: TerminalManager) -> dict[str, Any]:
    """What the page shows. Every change answers with it, so the page never shows an old state."""
    latest = runs.latest_runs(entry.slug)
    return {
        "agents": [
            {**_agent(entry, agent), "run": _run(entry, latest.get(agent.id), terminals)}
            for agent in store.list_agents(entry)
        ]
    }


def _agent(entry: ProjectEntry, agent: AgentConfig) -> dict[str, Any]:
    return {
        **asdict(agent),
        "folder_label": folder_label(entry.slug, agent.folder),
        # A worktree may have been removed since the agent was saved
        "folder_exists": Path(agent.folder).is_dir(),
    }


def _run(entry: ProjectEntry, run: runs.Run | None, terminals: TerminalManager) -> dict[str, Any] | None:
    """A run as the page shows it. Whether it still runs is known by its terminal, not by the database."""
    if run is None:
        return None
    session = terminals.run_session(entry.slug, run.session_id)
    running = bool(session and session.alive)
    if running:
        status = run.status or "running"
    else:
        # Whatever it reported before, it ended without finishing
        status = "done" if run.status == "done" else "stopped"
    return {
        "id": run.id,
        "status": status,
        "summary": run.summary,
        "running": running,
        # Its terminal stays readable after it ended, until the next run or until Dusk stops
        "terminal_id": session.id if session else None,
        "resumable": run.resumable and not running,
        "started_at": run.started_at,
        "ended_at": run.ended_at,
    }
