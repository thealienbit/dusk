"""Architecture in columns, read left to right."""

from __future__ import annotations

from typing import Any

from dusk.excalidraw.exlib import Diagram
from dusk.excalidraw.templates.building_blocks import (
    draw_edges,
    draw_header,
    draw_legend_row,
    finalize_frame,
    fit_height,
)


def columns_arch(
    d: Diagram,
    ox: float,
    oy: float,
    *,
    frame_id: str = "F_cols",
    frame_name: str = "System Architecture",
    title: str,
    subtitle: str = "",
    columns: list[dict[str, Any]],
    edges: list[dict[str, Any]] | None = None,
    foundation: dict[str, Any] | None = None,
    legend_items: list[tuple[str, str, str, bool]] | None = None,
    mod: Any | None = None,
    col_width: float = 390,
    col_gap: float = 150,
    row_gap: float = 46,
    min_node_h: float = 110,
    align: str = "top",
) -> tuple[float, float]:
    """Build a left-to-right column architecture diagram with automatic spacing.

    Each column dict: {"title": "CLIENTS", "nodes": [{"id", "text", "fill", "shape", ...}]}
    Optional `foundation`: {"id": "found", "text": "...", "fill": "grey"}
    """
    n_cols = max(1, len(columns))
    margin_x = 48.0
    est_w = margin_x * 2 + n_cols * col_width + (n_cols - 1) * col_gap
    frame_el = d.frame(frame_id, ox, oy, est_w, 400, frame_name)

    content_w = est_w - margin_x * 2
    y_start = draw_header(d, ox, oy, frame_id, title, subtitle, content_w) + 18

    # Precompute node heights per column
    col_heights: list[tuple[list[float], float]] = []
    max_col_h = 0.0
    for col in columns:
        heights: list[float] = []
        for node in col.get("nodes", []):
            shape = node.get("shape", "rectangle")
            size = node.get("size", 14)
            h = fit_height(d, node.get("text", ""), col_width, node.get("h", min_node_h), shape, size)
            heights.append(h)
        total = sum(heights) + max(0, len(heights) - 1) * row_gap
        col_heights.append((heights, total))
        max_col_h = max(max_col_h, total)

    node_col_index: dict[str, int] = {}
    body_top = y_start + 38
    for ci, col in enumerate(columns):
        cx = ox + margin_x + ci * (col_width + col_gap)
        if col.get("title"):
            d.text(cx, y_start, col["title"], size=14, color=col.get("color", "grey"), frame=frame_id)
        heights, total = col_heights[ci]
        cy = body_top + ((max_col_h - total) / 2 if align == "center" else 0.0)
        for node, nh in zip(col.get("nodes", []), heights):
            node_col_index[node["id"]] = ci
            d.box(
                node["id"],
                cx,
                cy,
                col_width,
                nh,
                node.get("text", ""),
                fill=node.get("fill", "blue"),
                shape=node.get("shape", "rectangle"),
                size=node.get("size", 14),
                dashed=bool(node.get("dashed", False)),
                stroke=node.get("stroke", "dark"),
                sw=node.get("sw", 1),
                align=node.get("align", "center"),
                valign=node.get("valign", "middle"),
                frame=frame_id,
            )
            cy += nh + row_gap

    cur_y = body_top + max_col_h + 44

    if foundation:
        fw = content_w
        fh = fit_height(
            d,
            foundation.get("text", ""),
            fw,
            foundation.get("h", 96),
            "rectangle",
            foundation.get("size", 14),
        )
        d.box(
            foundation.get("id", f"{frame_id}_foundation"),
            ox + margin_x,
            cur_y,
            fw,
            fh,
            foundation.get("text", ""),
            fill=foundation.get("fill", "grey"),
            stroke=foundation.get("stroke", "dark"),
            dashed=bool(foundation.get("dashed", False)),
            size=foundation.get("size", 14),
            align=foundation.get("align", "center"),
            frame=frame_id,
            grow="pos",
        )
        cur_y += fh + 42

    # Connect edges with column-aware defaults
    for edge in edges or []:
        src, dst = edge["src"], edge["dst"]
        if src not in d.by_id or dst not in d.by_id:
            continue
        sides = edge.get("sides")
        if sides is None and src in node_col_index and dst in node_col_index:
            sc, dc = node_col_index[src], node_col_index[dst]
            if sc < dc:
                sides = "r,l"
            elif sc > dc:
                sides = "l,r"
        draw_edges(d, [{**edge, "sides": sides}], frame_id)

    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, est_w)

    return finalize_frame(d, frame_el, ox, oy, est_w, cur_y, mod)
