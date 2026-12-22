"""What happens when: bars and milestones on a shared time axis."""

from __future__ import annotations

from typing import Any

from dusk.core.vault import VaultError
from dusk.excalidraw.exlib import Diagram, line_w, text_size, wrap
from dusk.excalidraw.templates.building_blocks import (
    LABEL_SIZE,
    draw_header,
    draw_label,
    draw_legend_row,
    draw_line,
    draw_node,
    finalize_frame,
    fit_height,
    label_px,
    wrap_label,
)

INSET = 5.0  # keeps bars that follow each other from touching
ROW_GAP = 14.0
MARK = 30.0


def _check_input(periods: list[str], lanes: list[dict[str, Any]], milestones: list[dict[str, Any]]) -> None:
    if not periods:
        raise VaultError("timeline needs at least one period")
    n = len(periods)
    for lane in lanes:
        for item in lane.get("items", []):
            if not 0 <= item["start"] < item["end"] <= n:
                raise VaultError(
                    f"timeline item {item.get('text', '')!r} runs from {item['start']} to {item['end']}; "
                    f"start must come before end, and both must be from 0 to {n}, the end of {periods[-1]!r}"
                )
    for m in milestones:
        if not 0 <= m["at"] <= n:
            raise VaultError(f"timeline milestone {m.get('text', '')!r} is at {m['at']}; use 0 to {n}")


def _stack(spans: list[tuple[float, float]]) -> list[int]:
    """Give each span the first row where it does not touch another one."""
    row_of = [0] * len(spans)
    rows: list[list[tuple[float, float]]] = []
    for n in sorted(range(len(spans)), key=lambda i: spans[i]):
        lo, hi = spans[n]
        for r, taken in enumerate(rows):
            if all(hi <= a or b <= lo for a, b in taken):
                break
        else:
            r = len(rows)
            rows.append([])
        rows[r].append((lo, hi))
        row_of[n] = r
    return row_of


def timeline(
    d: Diagram,
    ox: float,
    oy: float,
    *,
    frame_id: str = "F_timeline",
    frame_name: str = "Timeline",
    title: str,
    subtitle: str = "",
    periods: list[str],
    lanes: list[dict[str, Any]],
    milestones: list[dict[str, Any]] | None = None,
    legend_items: list[tuple[str, str, str, bool]] | None = None,
    mod: Any | None = None,
    period_width: float | None = None,
    lane_label_w: float = 210,
    lane_gap: float = 22,
    min_bar_h: float = 58,
) -> tuple[float, float]:
    """Build a timeline with one lane per team or theme.

    Time is counted in periods from 0, so an item from 0 to 2 fills the first two periods and 2.5
    is halfway through the third. Items that overlap in time are stacked within their lane.
    """
    milestones = milestones or []
    _check_input(periods, lanes, milestones)
    font_px = round(LABEL_SIZE * d.fs)
    margin_x = 48.0
    longest = max(text_size(p, font_px)[0] for p in periods) / d.sp + 24
    unit = max(period_width or max(170.0, 1500.0 / len(periods)), longest)
    axis_x = ox + margin_x + lane_label_w
    axis_end = axis_x + unit * len(periods)
    total_w = axis_end - ox + 20 + margin_x

    frame_el = d.frame(frame_id, ox, oy, total_w, 400, frame_name)
    y = draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 20
    for n, period in enumerate(periods):
        tw, _ = text_size(period, font_px)
        x_px = (axis_x + (n + 0.5) * unit) * d.sp - tw / 2
        d.text(x_px, y * d.sp, period, size=font_px, color="grey", raw=True, frame=frame_id)
    grid_top = y + text_size("X", font_px)[1] / d.sp + 10
    y = grid_top + 12

    # Milestones get their own rows above the lanes, each with a name next to its diamond.
    names = [wrap_label(m.get("text", ""), 260, font_px) for m in milestones]
    spans = []
    for m, name in zip(milestones, names):
        x = axis_x + m["at"] * unit
        w = MARK / 2 + 4 + label_px(name, font_px)[0] / d.sp if name else MARK / 2
        before = x + w > axis_end and x - w > axis_x
        spans.append((x - w, x + MARK / 2 + 8) if before else (x - MARK / 2, x + w + 8))
    mark_rows = _stack(spans)
    mark_h = max([MARK] + [label_px(name, font_px)[1] / d.sp for name in names]) + 12
    marks = [(axis_x + m["at"] * unit, y + mark_rows[n] * mark_h + mark_h / 2) for n, m in enumerate(milestones)]
    y += mark_h * (max(mark_rows) + 1) + 8 if milestones else 0

    # Place the lanes before drawing them: the lines behind need to know where the last one ends.
    bars: list[tuple[dict[str, Any], str, float, float, float, float, str]] = []
    bands: list[tuple[dict[str, Any], float, float]] = []
    for li, lane in enumerate(lanes):
        items = lane.get("items", [])
        placed = []
        for item in items:
            x = axis_x + item["start"] * unit + INSET
            w = max((item["end"] - item["start"]) * unit - 2 * INSET, 14.0)
            size = item.get("size", 13)
            text = item.get("text", "")
            size_px = round(size * d.fs)
            room = w * d.ss - 44
            words = max((line_w(word, size_px) for word in text.split()), default=0.0)
            fits = words <= room and wrap(text, room, size_px).count("\n") < 3
            beside = "" if fits else wrap_label(text, 300, font_px)
            h = fit_height(d, text, w, min_bar_h, size=size) if fits else min_bar_h
            lo, hi = x - INSET + 0.01, x + w + INSET - 0.01
            if beside:
                bw, bh = label_px(beside, font_px)
                h = max(h, bh / d.sp)
                if x + w + bw / d.sp > axis_end and x - bw / d.sp > axis_x:
                    lo -= bw / d.sp
                else:
                    hi += bw / d.sp
            placed.append((item, x, w, h, beside, (lo, hi)))
        rows = _stack([p[-1] for p in placed])
        row_h = [max(p[3] for p, r in zip(placed, rows) if r == k) for k in range(max(rows, default=-1) + 1)]
        name_h = text_size(wrap(lane.get("label", ""), (lane_label_w - 30) * d.sp, round(15 * d.fs)), round(15 * d.fs))[1]
        inner = max(sum(row_h) + ROW_GAP * max(0, len(row_h) - 1), name_h / d.sp, min_bar_h)
        bands.append((lane, y, inner + 32))
        start = y + 16 + (inner - sum(row_h) - ROW_GAP * max(0, len(row_h) - 1)) / 2
        for n, ((item, x, w, h, beside, span), r) in enumerate(zip(placed, rows)):
            top = start + sum(row_h[:r]) + ROW_GAP * r + (row_h[r] - h) / 2
            name = item.get("id", f"{frame_id}_item{li}_{n}")
            bars.append(({**item, "fill": item.get("fill", lane.get("fill", "blue"))}, name, x, top, w, h, beside))
        y += inner + 32 + lane_gap
    grid_bottom = y - lane_gap + 10

    for n in range(len(periods) + 1):
        x = axis_x + n * unit
        draw_line(d, x, grid_top, x, grid_bottom, frame_id, color="#dee2e6")
    for li, (lane, top, h) in enumerate(bands):
        d.box(
            f"{frame_id}_lane{li}", ox + margin_x, top, total_w - margin_x * 2, h,
            fill="none", stroke="grey", frame=frame_id, grow="pos",
        )  # fmt: skip
        size_px = round(15 * d.fs)
        name = wrap(lane.get("label", f"Lane {li + 1}"), (lane_label_w - 30) * d.sp, size_px)
        text_y = (top + h / 2) * d.sp - text_size(name, size_px)[1] / 2
        d.text((ox + margin_x + 18) * d.sp, text_y, name, size=size_px, raw=True, frame=frame_id)
    for m, (x, my) in zip(milestones, marks):
        draw_line(d, x, my, x, grid_bottom, frame_id, color=m.get("color", "red"), dashed=True)

    for item, name, x, top, w, h, beside in bars:
        draw_node(d, {**item, "text": "" if beside else item.get("text", ""), "size": item.get("size", 13)},
                  x, top, w, h, frame_id, name=name)  # fmt: skip
        if beside:
            bw, bh = label_px(beside, font_px)
            before = x + w + bw / d.sp > axis_end and x - bw / d.sp > axis_x
            x_px = x * d.sp - bw - 2 if before else (x + w) * d.sp + 2
            draw_label(d, name, x_px, (top + h / 2) * d.sp - bh / 2, beside, font_px, "dark", frame_id)
    for n, (m, (x, my), name) in enumerate(zip(milestones, marks, names)):
        color = m.get("color", "red")
        d.box(
            f"{frame_id}_mark{n}", x - MARK / 2, my - MARK / 2, MARK, MARK,
            fill=m.get("fill", color), stroke=color, shape="diamond", frame=frame_id, grow="pos",
        )  # fmt: skip
        if name:
            w, h = label_px(name, font_px)
            before = spans[n][0] < x - MARK / 2 - 1
            x_px = (x - MARK / 2 - 4) * d.sp - w if before else (x + MARK / 2 + 4) * d.sp
            draw_label(d, f"{frame_id}_mark{n}", x_px, my * d.sp - h / 2, name, font_px, color, frame_id)

    cur_y = grid_bottom + 30
    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)
