"""The MCP server agents see: Dusk's own tools, plus those of the project's MCP servers."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from mcp import stdio_server
from mcp.server import NotificationOptions
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import CallToolResult, InputRequiredResult, Tool

from dusk.common.errors import DuskError
from dusk.mcp.gateway import store
from dusk.mcp.gateway.connection import Connection
from dusk.mcp.gateway.secrets import read_secrets
from dusk.mcp.gateway.servers import ProjectServer, visible_tools

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _close_after(server: MCPServer) -> AsyncIterator[None]:
    try:
        yield
    finally:
        assert isinstance(server, GatewayServer)
        await server.close()


class GatewayServer(MCPServer):
    """Lists the project's tools from the saved lists, and starts a server on its first call."""

    def __init__(self, name: str, *, project: str, servers: list[ProjectServer], **options: Any) -> None:
        super().__init__(name, lifespan=_close_after, **options)
        self._project = project
        known = read_secrets(project)
        self._servers: dict[str, ProjectServer] = {}
        self._connections: dict[str, Connection] = {}
        self._forwarded: dict[str, dict[str, Tool]] = {}
        for server in servers:
            assert server.spec is not None
            self._servers[server.name] = server
            self._connections[server.name] = Connection(project, server.spec, known)
            self._forwarded[server.name] = _as_shown(server.tools)

    async def list_tools(self) -> list[Tool]:
        own = await super().list_tools()
        return [*own, *(tool for tools in self._forwarded.values() for tool in tools.values())]

    async def call_tool(
        self, name: str, arguments: dict[str, Any], context: Context[Any, Any] | None = None
    ) -> CallToolResult | InputRequiredResult:
        # A hidden tool is not in the list, so it is refused as unknown.
        server = next((server for server, tools in self._forwarded.items() if name in tools), None)
        if server is None:
            return await super().call_tool(name, arguments, context)
        connection = self._connections[server]
        try:
            result = await connection.call(
                name.removeprefix(f"{server}__"), arguments, context.report_progress if context else None
            )
        except DuskError as error:
            raise ToolError(str(error)) from error
        await self._save_new_tools(server, context)
        if result.structured_content is not None and not isinstance(result.structured_content, dict):
            # Older agents only accept an object here. The result's text says the same.
            result = result.model_copy(update={"structured_content": None})
        return result

    async def _save_new_tools(self, name: str, context: Context[Any, Any] | None) -> None:
        """If the server now has other tools than the saved list, save them and tell the agent."""
        spec = self._servers[name].spec
        offers = self._connections[name].offers
        assert spec is not None and offers is not None
        shown = _as_shown(visible_tools(spec, offers.tools)[0])
        if shown == self._forwarded[name]:
            return
        self._forwarded[name] = shown
        try:
            await asyncio.to_thread(store.update_tools, self._project, name, spec.fingerprint, offers)
        except Exception:
            logger.exception("could not save the tool list of MCP server %r", name)
        if context is not None:
            await context.notify_tools_changed()  # agents on protocol 2026-07-28 or later
            await context.session.send_tool_list_changed()  # agents on an earlier one

    async def close(self) -> None:
        await asyncio.gather(*(connection.close() for connection in self._connections.values()))

    async def run_stdio_async(self) -> None:
        # As in MCPServer, but also tells agents on older protocols that the tool list can change.
        server = self._lowlevel_server
        options = server.create_initialization_options(NotificationOptions(tools_changed=True))
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream, options)


def _as_shown(tools: dict[str, dict[str, Any]]) -> dict[str, Tool]:
    shown = {}
    for name, saved in tools.items():
        tool = Tool.model_validate(saved).model_copy(update={"name": name})
        if tool.output_schema is not None and tool.output_schema.get("type") != "object":
            tool = tool.model_copy(update={"output_schema": None})  # see structured_content above
        shown[name] = tool
    return shown
