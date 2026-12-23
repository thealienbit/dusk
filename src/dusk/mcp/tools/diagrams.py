"""Write, check and render Excalidraw diagrams."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from dusk.excalidraw.guide import GUIDE_HINT, diagram_guide as get_diagram_guide
from dusk.excalidraw.runner import (
    build_diagrams,
    check_diagrams,
    discover_diagrams,
    render_diagram,
)
from dusk.mcp.session import DuskSession
from dusk.mcp.tools import ToolDecorator


def register(tool: ToolDecorator, session: DuskSession) -> None:
    @tool()
    def diagram_guide() -> dict[str, Any]:
        """How to write an Excalidraw diagram: where the files go, the module format, ready-made
        layouts, colors, and a working example. Call this before creating or changing one."""
        if not session.active_slug:
            return get_diagram_guide()
        entry, _ = session.require_active()
        return {"project": entry.slug, **get_diagram_guide(entry.vault_path)}

    @tool()
    def diagram_list() -> dict[str, Any]:
        """List Excalidraw diagram sets, frame modules, and existing .excalidraw.md outputs
        in the active project vault. To write one, call diagram_guide first."""
        entry, _ = session.require_active()
        info = discover_diagrams(entry.vault_path)
        hint = {} if info["drawings"] else {"hint": f"This project has no diagrams yet. {GUIDE_HINT}"}
        return {"project": entry.slug, **info, **hint}

    @tool()
    def diagram_check(
        name: str | None = None,
        modules: list[str] | None = None,
        font_scale: float = 1.6,
    ) -> dict[str, Any]:
        """Validate Excalidraw diagram layout (grown boxes, overlapping shapes, elements outside
        frames, arrows through boxes, text sticking out of boxes) without writing files."""
        entry, _ = session.require_active()
        checked = check_diagrams(entry.vault_path, name=name, modules=modules, font_scale=font_scale)
        hint = {} if checked["results"] else {"hint": f"Nothing was checked: no diagrams yet. {GUIDE_HINT}"}
        return {"project": entry.slug, **checked, **hint}

    @tool()
    def diagram_build(
        name: str | None = None,
        font_scale: float = 1.6,
    ) -> dict[str, Any]:
        """Build one or all Excalidraw diagrams into the vault's Excalidraw/ folder with
        stable element IDs. Refuses to write if layout problems exist."""
        entry, _ = session.require_active()
        return {"project": entry.slug, **build_diagrams(entry.vault_path, name=name, font_scale=font_scale)}

    @tool()
    def diagram_render(
        target: str,
        out_path: str | None = None,
        width: int | None = None,
        height: int | None = None,
        font_scale: float = 1.6,
    ) -> dict[str, Any]:
        """Render a diagram drawing or frame module to PNG using headless Chrome/Chromium
        for visual inspection. Shows the whole drawing, scaled down to fit width and height if given."""
        entry, _ = session.require_active()
        return {
            "project": entry.slug,
            **render_diagram(
                entry.vault_path,
                target=target,
                out_path=Path(out_path) if out_path else None,
                width=width,
                height=height,
                font_scale=font_scale,
            ),
        }
