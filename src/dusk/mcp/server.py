"""User-level multi-project stdio MCP server for Dusk documentation vaults."""

from __future__ import annotations

import functools
import textwrap
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from dusk.agentcontext.guide import short_guide
from dusk.agentcontext.rules import project_rules
from dusk.constants import APP_NAME, __version__
from dusk.mcp.session import DuskSession
from dusk.mcp.tools import audit, background_agents, diagrams, projects, runtime, vault
from dusk.registry import ProjectEntry

if TYPE_CHECKING:
    from dusk.mcp.gateway.servers import ProjectServer

# The order agents see the tools in
TOOL_MODULES = (projects, vault, audit, diagrams, runtime, background_agents)


SELECTED = "Project `{slug}` is already selected: call `select_project` only to work on another one.\n\n"

HAS_RULES = "This project has its own rules. If you have not read them yet, call `dusk_guide` before you start.\n\n"

NOT_SELECTED = (
    "Call `list_projects` or `select_project(project=..., path=...)` first: "
    "the other tools work on the selected project.\n\n"
)


def build_server(session: DuskSession | None = None, project: ProjectEntry | None = None) -> Any:
    """Dusk's MCP server. With a project, it starts on that project and has its MCP servers' tools."""
    from mcp.server.mcpserver.exceptions import ToolError

    session = session or DuskSession()
    if project is not None and session.active_slug is None:
        try:
            session.select_project(project=project.slug)
        except Exception:
            pass  # Such as a missing vault: the agent sees why when it selects the project itself
    opening = NOT_SELECTED
    if session.active_slug:
        opening = SELECTED.format(slug=session.active_slug)
        if project_rules(session.registry.get(session.active_slug)):
            opening += HAS_RULES
    server = _create_server(project, opening)
    one_at_a_time = threading.Lock()

    def tool(name: str | None = None) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Register a tool that runs alone and reports its errors to the agent.

        The SDK runs tools in parallel threads, where two updates to a page would lose one of
        them. It also hides the text of any exception other than ToolError.
        """

        def register(fn: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(fn)
            def call(*args: Any, **kwargs: Any) -> Any:
                with one_at_a_time:
                    try:
                        return fn(*args, **kwargs)
                    except Exception as error:
                        raise ToolError(str(error)) from error

            return server.tool(name=name)(call)

        return register

    for module in TOOL_MODULES:
        module.register(tool, session)
    return server


def _create_server(project: ProjectEntry | None, opening: str) -> Any:
    from mcp.server.mcpserver import MCPServer

    from dusk.mcp.gateway.servers import list_servers

    dusk_instructions = opening + short_guide()
    instructions = dusk_instructions
    if project is not None:
        try:
            servers = list_servers(project)
            instructions += _describe_servers(project, servers)
            if usable := [server for server in servers if server.status in ("ready", "login needed")]:
                from dusk.mcp.gateway.server import GatewayServer

                return GatewayServer(
                    APP_NAME, project=project.slug, servers=usable, version=__version__, instructions=instructions
                )
        except Exception as error:
            # Whatever is wrong with the project's servers, Dusk's own tools must keep working.
            instructions = (
                f"{dusk_instructions}\nThe MCP servers of project `{project.slug}` are unavailable: {error}\n"
            )
    return MCPServer(APP_NAME, version=__version__, instructions=instructions)


def _describe_servers(project: ProjectEntry, servers: list[ProjectServer]) -> str:
    if not servers:
        return ""
    lines = [
        "",
        f"MCP servers of project `{project.slug}`, from its `_meta/mcp.yaml`. They do not depend on `select_project`.",
        "Only the user may approve a server, log in or enter a secret: give them the command, do not run it yourself.",
    ]
    for server in servers:
        if server.status == "ready":
            lines.append(f"- `{server.name}`: its tools start with `{server.name}__`.")
            if server.instructions:
                lines.append(textwrap.indent(server.instructions.strip(), "  "))
        elif server.status == "login needed":
            lines.append(f"- `{server.name}`: its tools start with `{server.name}__`, but first {server.todo}.")
        else:
            lines.append(f"- `{server.name}`: unavailable ({server.status}). To fix it: {server.todo}.")
    return "\n".join(lines) + "\n"
