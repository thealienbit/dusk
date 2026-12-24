"""Design a project's autonomous agents with the user, and report on a run. Only the user starts them."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from dusk.background_agents import runs, store
from dusk.mcp.session import DuskSession
from dusk.mcp.tools import ToolDecorator


def register(tool: ToolDecorator, session: DuskSession) -> None:
    @tool()
    def list_background_agents() -> dict[str, Any]:
        """List the active project's autonomous agents with their full settings. Pass an agent's
        `version` to update_background_agent."""
        entry, _ = session.require_active()
        return {"project": entry.slug, "agents": [asdict(agent) for agent in store.list_agents(entry)]}

    @tool()
    def create_background_agent(
        name: str, description: str, instructions: str, cli: str, folder: str
    ) -> dict[str, Any]:
        """Save a new autonomous agent for the active project. First show the user every setting,
        with the full instructions, and wait until they agree. Saving does not start it: the user does.

        description: one line for its card. instructions: all the agent is told when it starts, so
        write them for an agent that has not seen this conversation. cli: claude, codex, opencode,
        cursor or agy. folder: a repository's name, "vault", or the path of a worktree or subfolder."""
        entry, _ = session.require_active()
        agent = store.create_agent(
            entry, name=name, description=description, instructions=instructions, cli=cli, folder=folder
        )
        return {"project": entry.slug, "created": asdict(agent)}

    @tool()
    def update_background_agent(
        name: str,
        version: int,
        new_name: str | None = None,
        description: str | None = None,
        instructions: str | None = None,
        cli: str | None = None,
        folder: str | None = None,
    ) -> dict[str, Any]:
        """Change an autonomous agent of the active project. First show the user what will change, and
        wait until they agree. Give only the settings to change; `instructions` replaces the whole
        text. `version` is the one from list_background_agents, so you don't overwrite a newer edit."""
        entry, _ = session.require_active()
        agent = store.update_agent(
            entry,
            name,
            version,
            new_name=new_name,
            description=description,
            instructions=instructions,
            cli=cli,
            folder=folder,
        )
        return {"project": entry.slug, "updated": asdict(agent)}

    @tool()
    def report_agent_run(run: str, status: str, summary: str) -> dict[str, Any]:
        """Tell the user how your run as an autonomous agent is going. Only for a session whose
        instructions give you a run id.

        status: working, needs_you (before you ask the user something) or done. summary: one short
        line for the agent's card, such as your question or what came of the run."""
        runs.report_run(run, status, summary)
        return {"run": run, "status": status}
