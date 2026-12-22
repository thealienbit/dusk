"""Pieces every layout is built from: box sizing, the header, arrows, the legend row and the frame."""

from __future__ import annotations

from typing import Any

from dusk.excalidraw.exlib import STROKE, Diagram, _base, _id, text_size, wrap

LABEL_SIZE = 12


def fit_height(
    d: Diagram,
    text: str,
    w: float,
    min_h: float,
    shape: str = "rectangle",
    size: float = 15,
) -> float:
    """Return a design-unit box height guaranteed not to trigger auto-grow overflow."""
    if not text:
        return min_h
    w_px = w * d.ss
    font_px = round(size * d.fs)
    pad = 22 if shape == "rectangle" else 0
    inner_w = (w_px - 2 * pad) if shape == "rectangle" else w_px * (0.68 if shape == "ellipse" else 0.6)
    wrapped = wrap(text, max(40.0, inner_w), font_px)
    _, th = text_size(wrapped, font_px)
    if shape == "rectangle":
        need_px = th + 40
    elif shape == "ellipse":
        need_px = th / 0.68 + 20
    else:
        need_px = th * 1.9 + 36
    return max(min_h, need_px / d.ss + 4)


def header_height(d: Diagram, title: str, subtitle: str, content_w: float) -> float:
    h = 96.0
    if subtitle:
        font_px = round(15 * d.fs)
        wrapped = wrap(subtitle, max(200.0, content_w * d.sp), font_px)
        _, th = text_size(wrapped, font_px)
        h += th / d.sp + 26.0
    return h


def draw_header(
    d: Diagram,
    ox: float,
    oy: float,
    frame_id: str,
    title: str,
    subtitle: str,
    content_w: float,
) -> float:
    d.text(ox + 44, oy + 32, title, size=32, frame=frame_id)
    if subtitle:
        d.text(ox + 44, oy + 84, subtitle, size=15, color="grey", w=content_w, frame=frame_id)
    return oy + header_height(d, title, subtitle, content_w)


def draw_edges(
    d: Diagram,
    edges: list[dict[str, Any]],
    frame_id: str,
    default_sides: str | None = None,
) -> None:
    for edge in edges:
        src = edge["src"]
        dst = edge["dst"]
        if src not in d.by_id or dst not in d.by_id:
            continue
        d.arrow(
            src,
            dst,
            label=edge.get("label"),
            sides=edge.get("sides", default_sides),
            via=edge.get("via"),
            dashed=bool(edge.get("dashed", False)),
            color=edge.get("color", "dark"),
            size=edge.get("size", 12),
            label_at=edge.get("label_at", 0.5),
            sw=edge.get("sw", 1),
            head=edge.get("head", "arrow"),
            tail=edge.get("tail"),
            frame=frame_id,
            label_dx=edge.get("label_dx", 0),
            label_dy=edge.get("label_dy", 0),
        )


def draw_legend_row(
    d: Diagram,
    ox: float,
    y: float,
    frame_id: str,
    prefix: str,
    items: list[tuple[str, str, str, bool]] | None,
    max_width: float,
) -> tuple[float, float]:
    """Draw a wrapping legend row and return (bottom_y, required_width)."""
    if not items:
        return y, 0.0
    d.text(ox + 44, y, "LEGEND", size=15, color="grey", frame=frame_id)
    item_w = 270.0
    gap = 24.0
    per_row = max(1, int((max_width - 88 + gap) // (item_w + gap)))
    row_y = y + 34
    max_row_w = 0.0
    for idx, (label, color, shape, dashed) in enumerate(items):
        r, c = divmod(idx, per_row)
        bx = ox + 44 + c * (item_w + gap)
        by = row_y + r * 82
        d.box(
            f"{prefix}_leg{idx}",
            bx,
            by,
            item_w,
            58,
            label,
            fill=color,
            shape=shape,
            size=12,
            dashed=dashed,
            stroke="grey" if dashed and color == "grey" else "dark",
            frame=frame_id,
        )
        max_row_w = max(max_row_w, (c + 1) * item_w + c * gap)
    total_rows = (len(items) + per_row - 1) // per_row
    return row_y + total_rows * 82, max_row_w + 88


def finalize_frame(
    d: Diagram,
    frame_el: dict[str, Any],
    ox: float,
    oy: float,
    width: float,
    bottom_y: float,
    mod: Any | None = None,
) -> tuple[float, float]:
    """Ensure the frame wraps every element in it with safe margin and update mod.W/mod.H."""
    fid = frame_el["id"]
    max_right_px = (ox + width) * d.sp
    max_bottom_px = (bottom_y + 40) * d.sp
    for e in d.els:
        if e.get("frameId") == fid and e["type"] != "arrow":
            max_right_px = max(max_right_px, e["x"] + e["width"] + 48)
            max_bottom_px = max(max_bottom_px, e["y"] + e["height"] + 48)
    frame_el["width"] = max_right_px - frame_el["x"]
    frame_el["height"] = max_bottom_px - frame_el["y"]
    final_w = frame_el["width"] / d.sp
    final_h = frame_el["height"] / d.sp
    if mod is not None:
        mod.W = round(final_w)
        mod.H = round(final_h)
    return final_w, final_h


def wrap_label(text: str, width_px: float, font_px: int) -> str:
    """Wrap, and drop spaces around each line, which would push centered lines off center."""
    return "\n".join(line.strip() for line in wrap(text, width_px, font_px).split("\n"))


def label_px(text: str, font_px: int) -> tuple[float, float]:
    """Return the size in pixels of the patch that `draw_label` draws."""
    tw, th = text_size(text, font_px)
    return tw + 16, th + 6


def draw_label(
    d: Diagram, name: str, x_px: float, y_px: float, text: str, font_px: int, color: str, frame_id: str
) -> None:
    """Draw text on a white patch, so the lines behind it do not cross the words."""
    w, h = label_px(text, font_px)
    d.box(
        f"lbl_{name}",
        x_px,
        y_px,
        w,
        h,
        text,
        fill="white",
        stroke="transparent",
        size=font_px,
        frame=frame_id,
        raw=True,
    )
    d.els[-1]["strokeColor"] = "#495057" if color == "dark" else STROKE.get(color, color)


def draw_line(
    d: Diagram,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    frame_id: str,
    color: str = "grey",
    dashed: bool = False,
    sw: float = 1,
) -> dict[str, Any]:
    """Draw a plain line that is not attached to any box, and return it."""
    dx, dy = (x2 - x1) * d.sp, (y2 - y1) * d.sp
    return d._add(
        _base(
            "line",
            x1 * d.sp,
            y1 * d.sp,
            abs(dx),
            abs(dy),
            id=_id(),
            strokeColor=STROKE.get(color, color),
            strokeWidth=sw,
            strokeStyle="dashed" if dashed else "solid",
            points=[[0, 0], [dx, dy]],
            lastCommittedPoint=None,
            startArrowhead=None,
            endArrowhead=None,
            startBinding=None,
            endBinding=None,
            frameId=d._fid(frame_id),
        )
    )


def draw_node(
    d: Diagram,
    node: dict[str, Any],
    x: float,
    y: float,
    w: float,
    h: float,
    frame_id: str,
    *,
    name: str | None = None,
    fill: str = "blue",
    shape: str = "rectangle",
) -> None:
    """Draw a node dict as a box of exactly this size."""
    d.box(
        name or node["id"],
        x,
        y,
        w,
        h,
        node.get("text", node.get("id", "")),
        fill=node.get("fill", fill),
        shape=node.get("shape", shape),
        size=node.get("size", 14),
        dashed=bool(node.get("dashed", False)),
        stroke=node.get("stroke", "dark"),
        sw=node.get("sw", 1),
        frame=frame_id,
        grow="pos",
    )
