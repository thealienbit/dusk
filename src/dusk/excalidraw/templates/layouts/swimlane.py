"""A process that moves between people or services, one lane each."""

from __future__ import annotations

from typing import Any

from dusk.excalidraw.exlib import Diagram, text_size, wrap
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
    """Build a horizontal swimlane diagram on a grid, with arrows that go around the steps.

    Gaps widen when the arrows or their labels need room.
    """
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

    font_px = round(LABEL_SIZE * d.fs)
    steps = [step_def for _, placed in normalized_lanes for _, step_def in placed]
    heights = {
        st["id"]: fit_height(
            d,
            st.get("text", ""),
            step_width,
            st.get("h", min_step_h),
            st.get("shape", "rectangle"),
            st.get("size", 14),
        )
        for st in steps
    }
    names = [
        wrap(lane.get("label", lane.get("id", f"Lane {li + 1}")), (lane_label_w - 30) * d.sp, round(15 * d.fs))
        for li, lane in enumerate(lanes)
    ]

    def steps_width(grow: float) -> float:
        return (max_col + 1) * step_width + max_col * step_gap * grow + 60

    def arrange(grow: float) -> Placement:
        place = Placement({}, touch_cost=400.0, straight=True, sides=wanted_sides(routed))
        y = 0.0
        for (_, placed), name in zip(normalized_lanes, names):
            lane_h = max([min_step_h, *(heights[st["id"]] for _, st in placed)]) + 56 * grow
            place.borders.append(Rect(0, y * d.sp, (lane_label_w + steps_width(grow)) * d.sp, lane_h * d.sp))
            place.keep_clear.append(Rect(18 * d.sp, (y + lane_h / 2 - 14) * d.sp, *text_size(name, round(15 * d.fs))))
            for col, st in placed:
                x, h = lane_label_w + 28 + col * (step_width + step_gap * grow), heights[st["id"]] * d.ss
                place.boxes[st["id"]] = Rect(x * d.sp, (y + lane_h / 2) * d.sp - h / 2, step_width * d.ss, h)
                if st.get("shape", "rectangle") != "rectangle":
                    place.one_port.add(st["id"])
            y += lane_h + lane_gap * grow
        return place

    routed, others = split_edges(edges or [], heights)
    between = step_width * (d.sp - d.ss) + step_gap * d.sp
    labels = [wrap_label(e.get("label") or "", max(between - 50, 200), font_px) for e in routed]
    place, routes, _ = place_and_route(arrange, routed, [label_px(text, font_px) if text else None for text in labels])

    area = bounds(place, routes)
    total_w = max(area.w / d.sp, lane_label_w + steps_width(1)) + margin_x * 2
    frame_el = d.frame(frame_id, ox, oy, total_w, 400, frame_name)
    top = draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 20
    dx, dy = (ox + margin_x) * d.sp - area.x, top * d.sp - area.y

    for li, (lane, placed) in enumerate(normalized_lanes):
        band, name_at = place.borders[li], place.keep_clear[li]
        # Outline-only swimlane band
        d.box(
            f"{frame_id}_lane_{li}",
            (band.x + dx) / d.sp,
            (band.y + dy) / d.sp,
            band.w / d.sp,
            band.h / d.sp,
            fill="none",
            stroke="grey",
            sw=1,
            frame=frame_id,
            grow="pos",
        )
        d.text(
            (name_at.x + dx) / d.sp,
            (name_at.y + dy) / d.sp,
            names[li],
            size=15,
            color=lane.get("color", "dark"),
            w=lane_label_w - 30,
            frame=frame_id,
        )
        for _, st in placed:
            box = place.boxes[st["id"]]
            d.box(
                st["id"],
                (box.x + dx) / d.sp,
                (box.y + dy) / d.sp,
                step_width,
                heights[st["id"]],
                st.get("text", ""),
                fill=st.get("fill", lane.get("fill", "blue")),
                shape=st.get("shape", "rectangle"),
                size=st.get("size", 14),
                dashed=bool(st.get("dashed", False)),
                stroke=st.get("stroke", "dark"),
                sw=st.get("sw", 1),
                frame=frame_id,
            )

    draw_routes(d, routed, routes, labels, dx, dy, font_px, frame_id)
    draw_edges(d, others, frame_id)

    cur_y = top + area.h / d.sp + lane_gap + 10
    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)
