"""An MCP server for test_mcp_gateway.py to connect to. Not a test itself.

Run it with no arguments for stdio, or with a port for HTTP. With TOKEN set, HTTP requires it.
With EVENTS set, HTTP requires a login; see upstream_login.py.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import RootModel

if starts := os.environ.get("STARTS"):
    with open(starts, "a", encoding="utf-8") as log:
        log.write(f"{os.getpid()}\n")
if os.environ.get("HANG"):
    time.sleep(60)

login = {}
if os.environ.get("EVENTS"):
    from upstream_login import options

    login = options(int(sys.argv[1]))

server = MCPServer("upstream", instructions="Search before you change anything.", **login)


class Numbers(RootModel[list[int]]):
    pass


@server.tool(annotations=ToolAnnotations(read_only_hint=True))
def search(text: str) -> str:
    """Search for text."""
    return f"found {text} in {os.getcwd()}"


@server.tool()
def token() -> str:
    """The value of TOKEN."""
    return os.environ.get("TOKEN", "")


@server.tool()
def numbers() -> Numbers:
    """A result that is a list, not an object."""
    return Numbers([1, 2])


@server.tool()
def fail() -> str:
    """Always fails."""
    raise ToolError("no such ticket")


@server.tool()
def slow() -> str:
    """Takes a second."""
    time.sleep(1)
    return "done"


@server.tool()
async def steps(context: Context) -> str:
    """Reports progress."""
    await context.report_progress(1, 2, "half way")
    return "done"


@server.tool()
def crash() -> str:
    """Stops the server."""
    os._exit(1)


@server.tool()
def drop_table() -> str:
    """Must be hidden."""
    return "dropped"


if (extra := os.environ.get("EXTRA")) and Path(extra).exists():

    @server.tool()
    def added_later() -> str:
        """Only there if the file EXTRA exists."""
        return "new"


if len(sys.argv) == 1:
    server.run()
else:
    import uvicorn
    from starlette.requests import Request
    from starlette.responses import PlainTextResponse

    app = server.streamable_http_app()

    async def with_token(scope, receive, send):
        expected = os.environ.get("TOKEN")
        if scope["type"] == "http" and expected:
            if Request(scope).headers.get("authorization") != f"Bearer {expected}":
                await PlainTextResponse("no", status_code=401)(scope, receive, send)
                return
        step_up = os.environ.get("STEP_UP")
        if step_up and scope["type"] == "http" and scope["path"] == "/mcp":
            if "write" not in Path(os.environ["EVENTS"]).read_text().split():
                needs = 'Bearer error="insufficient_scope", scope="write"'
                if Request(scope).headers.get("authorization"):
                    await PlainTextResponse("no", status_code=403, headers={"WWW-Authenticate": needs})(
                        scope, receive, send
                    )
                    return
        await app(scope, receive, send)

    uvicorn.run(with_token, port=int(sys.argv[1]), log_level="error")
