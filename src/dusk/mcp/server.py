"""User-level multi-project stdio MCP server for Dusk documentation vaults."""

from __future__ import annotations

import functools
import textwrap
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from dusk.constants import APP_NAME, __version__
from dusk.mcp.session import DuskSession
from dusk.mcp.tools import audit, diagrams, projects, runtime, vault
from dusk.registry import ProjectEntry

if TYPE_CHECKING:
    from dusk.mcp.gateway.servers import ProjectServer

# The order agents see the tools in
TOOL_MODULES = (projects, vault, audit, diagrams, runtime)


INSTRUCTIONS = """\
Dusk manages multiple project documentation vaults from one user-level MCP server.
Call `list_projects` or `select_project(project=..., path=...)` first to bind the active
project for this session. After selecting a project, all vault, audit, and diagram tools
operate on that project's vault.

Rules enforced by the vault tools:
- Prefer `create`, `update`, and `move` over editing vault files directly.
- Pass the `hash` from `read` as `expected_hash` on `update`/`move` to avoid clobbering edits.
- In-progress work lives in `work/<epic>/`; nothing new goes in the vault root.
- `decisions/` is append-only (only `superseded_by`); `archive/` is frozen.
- Pushed zones (`systems/`, `reference/`, `decisions/`, `archive/`, `Home.md`) may not link into `work/`.
- Use `refresh_queue` / `audit` to detect drift between source repos and `systems/`/`reference/` docs.
- Before writing or changing a diagram, call `diagram_guide`: it has the module format, layouts and an example.

How pages should read (full guide: `_meta/WRITING.md` in the vault; read it before `create` or `update`):
- Write for a developer who is new to the project. One idea per sentence; aim for under 25 words.
- Use a list or a table for more than three things.
- Say what a thing does before naming its file. Name the file, not every function.
- One page, one job: link to the page that covers a topic instead of repeating it.
- When you update a page, rewrite the section so it still reads well; do not append clauses.
- Look in `work/` and `archive/` for why a change was made, but write only what the code confirms.

Runtime:
- Runtime observability (`runtime_manifest`, `runtime_status`, `runtime_logs`) is strictly read-only:
  agents may help author `_meta/runtime.yaml` and read service logs for debugging, but never start,
  stop, or switch runtime services — instruct the user to run `dusk run ...` CLI commands instead.
- Services start in the order `_meta/runtime.yaml` lists them, so list each service below everything in
  its `depends_on`. After editing the file, call `runtime_manifest` and fix any `errors` it returns.
"""


def build_server(session: DuskSession | None = None, project: ProjectEntry | None = None) -> Any:
    """Dusk's MCP server. With a project, it also has the tools of that project's MCP servers."""
    from mcp.server.mcpserver.exceptions import ToolError

    session = session or DuskSession()
    server = _create_server(project)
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


def _create_server(project: ProjectEntry | None) -> Any:
    from mcp.server.mcpserver import MCPServer

    from dusk.mcp.gateway.servers import list_servers

    instructions = INSTRUCTIONS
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
            instructions = f"{INSTRUCTIONS}\nThe MCP servers of project `{project.slug}` are unavailable: {error}\n"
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
