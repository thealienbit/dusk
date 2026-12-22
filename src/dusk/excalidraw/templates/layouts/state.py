"""The states something can be in, and what moves it from one to the next."""

from __future__ import annotations

from typing import Any

from dusk.core.vault import VaultError
from dusk.excalidraw.exlib import Diagram
from dusk.excalidraw.templates.building_blocks import (
    LABEL_SIZE,
    draw_header,
    draw_label,
    draw_legend_row,
    draw_node,
    finalize_frame,
    fit_height,
    label_px,
    wrap_label,
)
from dusk.excalidraw.templates.routing import Placement, Rect, bounds, draw_routes, place_and_route

DOT = 36.0
INK = "#1e1e1e"


def _cells(states: list[dict[str, Any]], transitions: list[dict[str, Any]], cols: int) -> dict[str, tuple[int, int]]:
    if not states:
        raise VaultError("state_machine needs at least one state")
    cells: dict[str, tuple[int, int]] = {}
    for n, s in enumerate(states):
        cell = (int(s.get("row", n // max(1, cols))), int(s.get("col", n % max(1, cols))))
        if s["id"] in cells:
            raise VaultError(f"state_machine state id {s['id']!r} is used twice")
        if cell in cells.values():
            raise VaultError(f"state_machine has two states at row {cell[0]}, col {cell[1]}; move {s['id']!r}")
        if s.get("kind", "normal") not in ("start", "normal", "end"):
            raise VaultError(f"state_machine state {s['id']!r} has kind {s['kind']!r}; use start, normal or end")
        cells[s["id"]] = cell
    for n, t in enumerate(transitions):
        for end in ("src", "dst"):
            if t[end] not in cells:
                raise VaultError(f"state_machine transition {n} has unknown {end} {t[end]!r}; states: {list(cells)}")
    return cells


def state_machine(
    d: Diagram,
    ox: float,
    oy: float,
    *,
    frame_id: str = "F_states",
    frame_name: str = "State Machine",
    title: str,
    subtitle: str = "",
    states: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
    legend_items: list[tuple[str, str, str, bool]] | None = None,
    mod: Any | None = None,
    cols: int = 4,
    state_width: float = 280,
    col_gap: float = 200,
    row_gap: float = 130,
    min_state_h: float = 100,
) -> tuple[float, float]:
    """Build a state machine on a grid, with arrows that go around the states.

    A state of kind "start" is a dot and one of kind "end" is a ringed dot. A transition whose
    src and dst are the same loops back. Gaps widen when the arrows or their labels need room.
    """
    cells = _cells(states, transitions, cols)
    font_px = round(LABEL_SIZE * d.fs)
    margin_x = 48.0
    dots = {s["id"] for s in states if s.get("kind", "normal") != "normal"}
    rows = sorted({row for row, _ in cells.values()})
    columns = sorted({col for _, col in cells.values()})
    row_h = dict.fromkeys(rows, 0.0)
    dot_text: dict[str, str] = {}
    for s in states:
        text = s.get("text", "" if s["id"] in dots else s["id"])
        h = min_state_h
        if s["id"] in dots:
            dot_text[s["id"]] = wrap_label(text, state_width * d.sp, font_px)
        else:
            h = fit_height(d, text, state_width, min_state_h, s.get("shape", "rectangle"), s.get("size", 14))
        row_h[cells[s["id"]][0]] = max(row_h[cells[s["id"]][0]], h)

    def arrange(grow: float) -> Placement:
        row_y, y = {}, 0.0
        for row in rows:
            row_y[row] = y
            y += row_h[row] + row_gap * grow
        place = Placement({})
        for s in states:
            row, col = cells[s["id"]]
            x, y, w, h = columns.index(col) * (state_width + col_gap * grow), row_y[row], state_width, row_h[row]
            if s["id"] in dots:
                x, y, w, h = x + (w - DOT) / 2, y + (h - DOT) / 2, DOT, DOT
                place.one_port.add(s["id"])
                if dot_text[s["id"]]:
                    tw, th = label_px(dot_text[s["id"]], font_px)
                    place.keep_clear.append(Rect((x + w / 2) * d.sp - tw / 2, (y + h + 4) * d.sp, tw, th))
            elif s.get("shape", "rectangle") != "rectangle":
                place.one_port.add(s["id"])
            place.boxes[s["id"]] = Rect(x * d.sp, y * d.sp, w * d.sp, h * d.sp)
        return place

    labels = [wrap_label(t.get("label", ""), col_gap * d.sp - 50, font_px) for t in transitions]
    place, routes, _ = place_and_route(
        arrange, transitions, [label_px(text, font_px) if text else None for text in labels]
    )

    area = bounds(place, routes)
    total_w = max(margin_x * 2 + area.w / d.sp, 900.0)
    frame_el = d.frame(frame_id, ox, oy, total_w, 400, frame_name)
    top = draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 20
    dx, dy = (ox + margin_x) * d.sp - area.x, top * d.sp - area.y

    for s in states:
        x, y, w, h = place.boxes[s["id"]]
        x, y, w, h = (x + dx) / d.sp, (y + dy) / d.sp, w / d.sp, h / d.sp
        if s["id"] not in dots:
            draw_node(d, s, x, y, w, h, frame_id)
            continue
        ink = s.get("fill", INK)
        ring = s["kind"] == "end"
        d.box(s["id"], x, y, w, h, fill="none" if ring else ink, shape="ellipse", sw=2, frame=frame_id, grow="pos")
        if ring:
            d.box(
                f"{frame_id}_{s['id']}_dot", x + 8, y + 8, w - 16, h - 16,
                fill=ink, shape="ellipse", frame=frame_id, grow="pos",
            )  # fmt: skip
        if dot_text[s["id"]]:
            tw, _ = label_px(dot_text[s["id"]], font_px)
            x_px, y_px = (x + w / 2) * d.sp - tw / 2, (y + h + 4) * d.sp
            draw_label(d, f"{frame_id}_{s['id']}", x_px, y_px, dot_text[s["id"]], font_px, "dark", frame_id)

    draw_routes(d, transitions, routes, labels, dx, dy, font_px, frame_id)

    cur_y = top + area.h / d.sp + 40
    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)
