"""A process that moves between people or services, one lane each."""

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


def swimlane_flow(
    d: Diagram,
    ox: float,
    oy: float,
    *,
    frame_id: str = "F_flow",
    frame_name: str = "Workflow",
    title: str,
    subtitle: str = "",
    lanes: list[dict[str, Any]],
    edges: list[dict[str, Any]] | None = None,
    legend_items: list[tuple[str, str, str, bool]] | None = None,
    mod: Any | None = None,
    step_width: float = 310,
    step_gap: float = 110,
    lane_label_w: float = 210,
    lane_gap: float = 34,
    min_step_h: float = 104,
) -> tuple[float, float]:
    """Build a horizontal swimlane pipeline diagram aligned on a clean column grid."""
    margin_x = 48.0
    max_col = 0
    normalized_lanes: list[tuple[dict[str, Any], list[tuple[int, dict[str, Any]]]]] = []
    for lane in lanes:
        placed: list[tuple[int, dict[str, Any]]] = []
        next_col = 0
        for step_def in lane.get("steps", []):
            col = int(step_def.get("col", next_col))
            next_col = col + 1
            max_col = max(max_col, col)
            placed.append((col, step_def))
        normalized_lanes.append((lane, placed))

    n_cols = max_col + 1
    steps_area_w = n_cols * step_width + max(0, n_cols - 1) * step_gap + 60
    total_w = margin_x * 2 + lane_label_w + steps_area_w

    frame_el = d.frame(frame_id, ox, oy, total_w, 400, frame_name)
    y = draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 20

    for li, (lane, placed) in enumerate(normalized_lanes):
        step_heights = [
            fit_height(
                d,
                st.get("text", ""),
                step_width,
                st.get("h", min_step_h),
                st.get("shape", "rectangle"),
                st.get("size", 14),
            )
            for _, st in placed
        ]
        lane_h = max([min_step_h + 56] + [h + 56 for h in step_heights])

        # Outline-only swimlane band
        d.box(
            f"{frame_id}_lane_{li}",
            ox + margin_x,
            y,
            total_w - margin_x * 2,
            lane_h,
            fill="none",
            stroke="grey",
            sw=1,
            frame=frame_id,
            grow="pos",
        )
        d.text(
            ox + margin_x + 18,
            y + lane_h / 2 - 14,
            lane.get("label", lane.get("id", f"Lane {li + 1}")),
            size=15,
            color=lane.get("color", "dark"),
            w=lane_label_w - 30,
            frame=frame_id,
        )

        for (col, st), sh in zip(placed, step_heights):
            sx = ox + margin_x + lane_label_w + 28 + col * (step_width + step_gap)
            sy = y + (lane_h - sh) / 2
            d.box(
                st["id"],
                sx,
                sy,
                step_width,
                sh,
                st.get("text", ""),
                fill=st.get("fill", lane.get("fill", "blue")),
                shape=st.get("shape", "rectangle"),
                size=st.get("size", 14),
                dashed=bool(st.get("dashed", False)),
                stroke=st.get("stroke", "dark"),
                sw=st.get("sw", 1),
                frame=frame_id,
            )

        y += lane_h + lane_gap

    draw_edges(d, edges or [], frame_id)

    cur_y = y + 10
    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)
