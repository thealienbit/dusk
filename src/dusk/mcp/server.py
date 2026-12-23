"""User-level multi-project stdio MCP server for Dusk documentation vaults."""

from __future__ import annotations

import functools
import threading
from collections.abc import Callable
from typing import Any

from dusk.constants import APP_NAME, __version__
from dusk.mcp.session import DuskSession
from dusk.mcp.tools import audit, diagrams, projects, runtime, vault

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


def build_server(session: DuskSession | None = None) -> Any:
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError

    session = session or DuskSession()
    server = MCPServer(APP_NAME, version=__version__, instructions=INSTRUCTIONS)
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
