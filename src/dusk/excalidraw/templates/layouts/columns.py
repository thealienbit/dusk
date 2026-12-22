"""Architecture in columns, read left to right."""

from __future__ import annotations

from typing import Any

from dusk.excalidraw.exlib import Diagram, text_size
from dusk.excalidraw.templates.building_blocks import (
    LABEL_SIZE,
    draw_edges,
    draw_header,
    draw_legend_row,
    finalize_frame,
    fit_height,
    label_px,
    wrap_label,
)
from dusk.excalidraw.templates.routing import (
    Placement,
    Rect,
    bounds,
    draw_routes,
    place_and_route,
    split_edges,
    wanted_sides,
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
    """Build a left-to-right column architecture diagram, with arrows that go around the boxes.

    Gaps widen when the arrows or their labels need room.

    Each column dict: {"title": "CLIENTS", "nodes": [{"id", "text", "fill", "shape", ...}]}
    Optional `foundation`: {"id": "found", "text": "...", "fill": "grey"}
    """
    margin_x = 48.0
    title_h = 38.0
    font_px = round(LABEL_SIZE * d.fs)
    n_cols = max(1, len(columns))
    least_w = margin_x * 2 + n_cols * col_width + (n_cols - 1) * col_gap
    heights = {
        node["id"]: fit_height(
            d,
            node.get("text", ""),
            col_width,
            node.get("h", min_node_h),
            node.get("shape", "rectangle"),
            node.get("size", 14),
        )
        for col in columns
        for node in col.get("nodes", [])
    }
    base_id = foundation.get("id", f"{frame_id}_foundation") if foundation else ""

    def arrange(grow: float) -> Placement:
        place = Placement({}, touch_cost=400.0, straight=True)
        totals = [
            sum(heights[node["id"]] for node in col.get("nodes", []))
            + max(0, len(col.get("nodes", [])) - 1) * row_gap * grow
            for col in columns
        ]
        tallest = max(totals, default=0.0)
        for ci, (col, total) in enumerate(zip(columns, totals)):
            x = ci * (col_width + col_gap * grow)
            if col.get("title"):
                tw, th = text_size(col["title"], round(14 * d.fs))
                place.keep_clear.append(Rect(x * d.sp, 0, tw, th))
            y = title_h + ((tallest - total) / 2 if align == "center" else 0.0)
            for node in col.get("nodes", []):
                h = heights[node["id"]]
                place.boxes[node["id"]] = Rect(x * d.sp, y * d.sp, col_width * d.ss, h * d.ss)
                if node.get("shape", "rectangle") != "rectangle":
                    place.one_port.add(node["id"])
                y += h + row_gap * grow
        if foundation:
            w = n_cols * col_width + (n_cols - 1) * col_gap * grow
            h = fit_height(d, foundation.get("text", ""), w, foundation.get("h", 96), "rectangle", foundation.get("size", 14))
            place.boxes[base_id] = Rect(0, (title_h + tallest + 44 * grow) * d.sp, w * d.sp, h * d.sp)
        place.sides = wanted_sides(routed)
        return place

    routed, others = split_edges(edges or [], {*heights, base_id} - {""})
    between = col_width * (d.sp - d.ss) + col_gap * d.sp
    labels = [wrap_label(e.get("label") or "", between - 50, font_px) for e in routed]
    place, routes, _ = place_and_route(arrange, routed, [label_px(text, font_px) if text else None for text in labels])

    area = bounds(place, routes)
    total_w = max(margin_x * 2 + area.w / d.sp, least_w)
    frame_el = d.frame(frame_id, ox, oy, total_w, 400, frame_name)
    top = draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 18
    dx, dy = (ox + margin_x) * d.sp - area.x, top * d.sp - area.y

    titled = [col for col in columns if col.get("title")]
    for col, spot in zip(titled, place.keep_clear):
        x, y = (spot.x + dx) / d.sp, (spot.y + dy) / d.sp
        d.text(x, y, col["title"], size=14, color=col.get("color", "grey"), frame=frame_id)
    for node in [node for col in columns for node in col.get("nodes", [])]:
        box = place.boxes[node["id"]]
        d.box(
            node["id"],
            (box.x + dx) / d.sp,
            (box.y + dy) / d.sp,
            col_width,
            heights[node["id"]],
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
    if foundation:
        box = place.boxes[base_id]
        d.box(
            base_id,
            (box.x + dx) / d.sp,
            (box.y + dy) / d.sp,
            box.w / d.sp,
            box.h / d.sp,
            foundation.get("text", ""),
            fill=foundation.get("fill", "grey"),
            stroke=foundation.get("stroke", "dark"),
            dashed=bool(foundation.get("dashed", False)),
            size=foundation.get("size", 14),
            align=foundation.get("align", "center"),
            frame=frame_id,
            grow="pos",
        )

    draw_routes(d, routed, routes, labels, dx, dy, font_px, frame_id)
    draw_edges(d, others, frame_id)

    cur_y = top + area.h / d.sp + 42
    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)
