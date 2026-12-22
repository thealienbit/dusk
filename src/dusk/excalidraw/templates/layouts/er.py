"""Database tables or entities, and how they relate."""

from __future__ import annotations

from typing import Any

from dusk.excalidraw.exlib import Diagram
from dusk.excalidraw.templates.building_blocks import (
    draw_edges,
    draw_header,
    draw_legend_row,
    draw_line,
    finalize_frame,
    fit_height,
)


def er_schema(
    d: Diagram,
    ox: float,
    oy: float,
    *,
    frame_id: str = "F_er",
    frame_name: str = "Data Model",
    title: str,
    subtitle: str = "",
    tables: list[dict[str, Any]],
    relations: list[dict[str, Any]] | None = None,
    legend_items: list[tuple[str, str, str, bool]] | None = None,
    mod: Any | None = None,
    cols: int = 3,
    table_width: float = 460,
    col_gap: float = 130,
    row_gap: float = 74,
) -> tuple[float, float]:
    """Build an ER / entity schema diagram with auto-sized field tables and FK arrows."""
    margin_x = 48.0
    placed: list[tuple[int, int, dict[str, Any]]] = []
    max_col = 0
    max_row = 0
    for idx, tbl in enumerate(tables):
        r = int(tbl.get("row", idx // max(1, cols)))
        c = int(tbl.get("col", idx % max(1, cols)))
        max_col = max(max_col, c)
        max_row = max(max_row, r)
        placed.append((r, c, tbl))

    n_cols = max_col + 1
    total_w = margin_x * 2 + n_cols * table_width + max(0, n_cols - 1) * col_gap
    frame_el = d.frame(frame_id, ox, oy, total_w, 400, frame_name)
    y_start = draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 22

    # Format each table as a crisp single card (header + divider + left-aligned fields)
    rendered_text: dict[str, str] = {}
    table_heights: dict[str, float] = {}
    row_heights: dict[int, float] = {}

    for r, _, tbl in placed:
        header = tbl.get("name", tbl["id"]).upper()
        fields = tbl.get("fields", [])
        lines = [header, "", *fields] if fields else [header]  # the divider goes on the empty line
        body = "\n".join(lines)
        rendered_text[tbl["id"]] = body
        th = fit_height(d, body, table_width, 110, "rectangle", tbl.get("size", 13))
        table_heights[tbl["id"]] = th
        row_heights[r] = max(row_heights.get(r, 0.0), th)

    row_y: dict[int, float] = {}
    cy = y_start
    for r in range(max_row + 1):
        row_y[r] = cy
        cy += row_heights.get(r, 110.0) + row_gap

    for r, c, tbl in placed:
        tx = ox + margin_x + c * (table_width + col_gap)
        ty = row_y[r]
        card = d.box(
            tbl["id"],
            tx,
            ty,
            table_width,
            table_heights[tbl["id"]],
            rendered_text[tbl["id"]],
            fill=tbl.get("fill", "grey"),
            stroke=tbl.get("stroke", "dark"),
            dashed=bool(tbl.get("dashed", False)),
            sw=tbl.get("sw", 1.5),
            size=tbl.get("size", 13),
            align="left",
            valign="top",
            frame=frame_id,
        )
        if tbl.get("fields"):
            text = d.els[-1]
            line_h = text["height"] / (text["text"].count("\n") + 1)
            line_y = (text["y"] + (text["text"].split("\n").index("") + 0.5) * line_h) / d.sp
            left, right = card["x"] / d.sp, (card["x"] + card["width"]) / d.sp
            line = draw_line(d, left, line_y, right, line_y, frame_id, color=tbl.get("stroke", "dark"))
            # Grouped, so that the divider follows when someone moves the card by hand.
            for part in (card, text, line):
                part["groupIds"] = [f"{card['id']}-card"]

    draw_edges(d, relations or [], frame_id)

    cur_y = cy
    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)
