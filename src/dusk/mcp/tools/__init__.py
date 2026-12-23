"""Dusk's own MCP tools, one module per area.

Each module has a `register` function that defines its tools. To add a tool, add it there.
`server.py` decides how every tool runs and reports errors.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

# `@tool()` or `@tool(name="list")`, as made by `build_server`
ToolDecorator = Callable[..., Callable[[Callable[..., Any]], Callable[..., Any]]]
