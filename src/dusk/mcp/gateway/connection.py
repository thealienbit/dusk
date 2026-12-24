"""A connection to one of a project's MCP servers."""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from typing import Any

import anyio
import httpx2
from mcp import (
    Client,
    ConnectionClosedError,
    MCPError,
    SessionNotFoundError,
    StdioServerParameters,
)
from mcp.client.streamable_http import streamable_http_client
from mcp_types import CallToolResult

from dusk.common.errors import DuskError
from dusk.mcp.gateway.manifest import McpServerSpec
from dusk.mcp.gateway.store import ServerTools

START_TIMEOUT = 60  # seconds; the first `npx` or `uvx` run also downloads the server
_STOP_TIMEOUT = 10  # the SDK gives a server about 6 seconds before it kills it
_HTTP_TIMEOUT = httpx2.Timeout(30, read=300)  # a server may hold a response open while it works

ProgressCallback = Callable[[float, float | None, str | None], Coroutine[Any, Any, None]]

# It logs every address at INFO, and an address can contain a secret.
logging.getLogger("httpx2").setLevel(logging.WARNING)


class _Link:
    """One run of the server, from connecting to disconnecting."""

    def __init__(self) -> None:
        self.ready = asyncio.Event()  # connected, or failed to
        self.stop = asyncio.Event()
        self.client: Client | None = None
        self.error: DuskError | None = None
        self.calls = 0
        self.retired = False


class Connection:
    """Connects on the first call, and connects again on the next call after a failure.

    Calls share one connection and can overlap. All methods must run in the same event loop.
    """

    def __init__(self, spec: McpServerSpec, secrets: dict[str, str]) -> None:
        self.name = spec.name
        self._spec = spec.with_secrets(secrets)
        self._secrets = [secrets[name] for name in spec.secret_names]
        self._link: _Link | None = None
        self._runs: set[asyncio.Task[None]] = set()
        self._http_error: int | None = None
        # What the server offered when it last connected
        self.offers: ServerTools | None = None

    async def connect(self) -> ServerTools:
        await self._connected()
        assert self.offers is not None
        return self.offers

    async def call(
        self, tool: str, arguments: dict[str, Any], on_progress: ProgressCallback | None = None
    ) -> CallToolResult:
        try:
            return await self._call(tool, arguments, on_progress)
        except SessionNotFoundError:
            # The server restarted and refused the call without running it, so it is safe to repeat.
            pass
        try:
            return await self._call(tool, arguments, on_progress)
        except SessionNotFoundError as error:
            raise DuskError(f"MCP server {self.name!r} keeps ending the connection") from error

    async def _call(
        self, tool: str, arguments: dict[str, Any], on_progress: ProgressCallback | None
    ) -> CallToolResult:
        link = await self._connected()
        assert link.client is not None
        link.calls += 1
        try:
            return await link.client.call_tool(tool, arguments, progress_callback=on_progress)
        except SessionNotFoundError:
            self._retire(link)
            raise
        except ConnectionClosedError as error:
            self._retire(link)
            raise DuskError(
                f"MCP server {self.name!r} stopped during this call, so it may or may not have "
                "finished. The next call connects to it again."
            ) from error
        except MCPError as error:
            raise DuskError(f"MCP server {self.name!r}: {self._explain(error)}") from error
        finally:
            link.calls -= 1
            if link.retired and not link.calls:
                link.stop.set()

    async def close(self) -> None:
        if self._link is not None:
            self._link.stop.set()
            self._link = None
        if self._runs:
            _, stuck = await asyncio.wait(self._runs, timeout=_STOP_TIMEOUT)
            for run in stuck:
                run.cancel()

    async def _connected(self) -> _Link:
        link = self._link
        if link is None:
            link = self._link = _Link()
            run = asyncio.create_task(self._run(link))
            self._runs.add(run)
            run.add_done_callback(self._runs.discard)
        await link.ready.wait()
        if link.error is not None:
            raise link.error
        return link

    def _retire(self, link: _Link) -> None:
        """Send later calls to a new connection. This one closes when its other calls finish."""
        link.retired = True
        if self._link is link:
            self._link = None

    async def _run(self, link: _Link) -> None:
        """Hold the connection open. The SDK needs one task to both open and close it."""
        try:
            # anyio's timeout, because the SDK can still stop the server's process after it.
            with anyio.fail_after(START_TIMEOUT) as limit:
                async with self._open() as client:
                    self.offers = await _read_offers(client)
                    limit.deadline = math.inf
                    link.client = client
                    link.ready.set()
                    await link.stop.wait()
        except Exception as error:
            link.error = DuskError(f"cannot connect to MCP server {self.name!r}: {self._explain(error)}")
        finally:
            self._retire(link)
            if link.client is None and link.error is None:
                link.error = DuskError(f"MCP server {self.name!r} is closed")
            link.ready.set()

    @asynccontextmanager
    async def _open(self) -> AsyncIterator[Client]:
        # Results go to the agent as they are, so it is the agent that checks them.
        if self._spec.command:
            server = StdioServerParameters(
                command=self._spec.command, args=self._spec.args, env=self._spec.env
            )
            async with Client(server, validate_tool_results=False) as client:
                yield client
            return
        async with httpx2.AsyncClient(
            headers=self._spec.headers,
            timeout=_HTTP_TIMEOUT,
            event_hooks={"response": [self._note_http_error]},
        ) as http:
            server = streamable_http_client(
                self._spec.url, http_client=http, keep_open_on_network_error=True
            )
            async with Client(server, validate_tool_results=False) as client:
                yield client

    async def _note_http_error(self, response: httpx2.Response) -> None:
        if response.request.method == "POST":
            self._http_error = response.status_code if response.status_code >= 400 else None

    def _explain(self, error: BaseException) -> str:
        """The reason for a failure, without any secrets."""
        while isinstance(error, BaseExceptionGroup):
            error = error.exceptions[0]
        if self._http_error in (401, 403):
            return (
                f"it refused the request (HTTP {self._http_error}). Check its `headers` and secrets. "
                "Dusk does not support servers that need an OAuth login yet."
            )
        if isinstance(error, TimeoutError):
            return f"it did not answer within {START_TIMEOUT} seconds"
        if isinstance(error, FileNotFoundError):
            return f"command {self._spec.command!r} was not found"
        if isinstance(error, ConnectionClosedError):
            cause = error.__cause__
            text = f"it could not be reached ({cause})" if cause else "it stopped before it was ready"
        else:
            text = str(error) or type(error).__name__
        if self._http_error:
            text += f" (HTTP {self._http_error})"
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return text


async def _read_offers(client: Client) -> ServerTools:
    tools = []
    cursor = None
    while True:
        page = await client.list_tools(cursor=cursor)
        tools += [tool.model_dump(mode="json", by_alias=True, exclude_none=True) for tool in page.tools]
        cursor = page.next_cursor
        if not cursor:
            return ServerTools(tools, client.instructions or "")


async def read_offers(spec: McpServerSpec, secrets: dict[str, str]) -> ServerTools:
    """Connect once, ask what the server offers, and disconnect."""
    connection = Connection(spec, secrets)
    try:
        return await connection.connect()
    finally:
        await connection.close()
