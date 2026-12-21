"""High-level reusable Excalidraw diagram templates with automatic layout.

These templates keep all coordinate math, spacing, box sizing, frame sizing, and legend
placement inside Dusk so project vault modules only declare their domain nodes and edges:

- `columns_arch`  — left-to-right column architecture (clients -> interfaces -> core -> storage)
- `layered_arch`  — top-to-bottom layered architecture with optional cross-cutting side rail
- `swimlane_flow` — horizontal swimlane pipeline / sequence flow across actors or services
- `er_schema`     — entity / database table schema grid with relation arrows
"""

from __future__ import annotations

from typing import Any

from dusk.excalidraw.exlib import Diagram, text_size, wrap
from dusk.excalidraw.legend import legend as draw_legend


def _fit_height(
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


def _header_height(d: Diagram, title: str, subtitle: str, content_w: float) -> float:
    h = 96.0
    if subtitle:
        font_px = round(15 * d.fs)
        wrapped = wrap(subtitle, max(200.0, content_w * d.sp), font_px)
        _, th = text_size(wrapped, font_px)
        h += th / d.sp + 26.0
    return h


def _draw_header(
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
    return oy + _header_height(d, title, subtitle, content_w)


def _draw_edges(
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


def _draw_legend_row(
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


def _finalize_frame(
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


# ---------------------------------------------------------------------------
# 1. Columns Architecture (Left -> Right)
# ---------------------------------------------------------------------------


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
    y_start = _draw_header(d, ox, oy, frame_id, title, subtitle, content_w) + 18

    # Precompute node heights per column
    col_heights: list[tuple[list[float], float]] = []
    max_col_h = 0.0
    for col in columns:
        heights: list[float] = []
        for node in col.get("nodes", []):
            shape = node.get("shape", "rectangle")
            size = node.get("size", 14)
            h = _fit_height(d, node.get("text", ""), col_width, node.get("h", min_node_h), shape, size)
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
        fh = _fit_height(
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
        _draw_edges(d, [{**edge, "sides": sides}], frame_id)

    if legend_items:
        cur_y, _ = _draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, est_w)

    return _finalize_frame(d, frame_el, ox, oy, est_w, cur_y, mod)


# ---------------------------------------------------------------------------
# 2. Layered Architecture (Top -> Bottom)
# ---------------------------------------------------------------------------


def layered_arch(
    d: Diagram,
    ox: float,
    oy: float,
    *,
    frame_id: str = "F_layers",
    frame_name: str = "Layered Architecture",
    title: str,
    subtitle: str = "",
    layers: list[dict[str, Any]],
    edges: list[dict[str, Any]] | None = None,
    side_rail: dict[str, Any] | None = None,
    legend_items: list[tuple[str, str, str, bool]] | None = None,
    mod: Any | None = None,
    width: float = 2200,
    node_gap: float = 44,
    layer_gap: float = 54,
    min_node_h: float = 104,
) -> tuple[float, float]:
    """Build a top-to-bottom layered architecture with optional right-hand side rail."""
    margin_x = 48.0
    rail_w = 340.0 if side_rail else 0.0
    rail_gap = 64.0 if side_rail else 0.0
    main_w = width - margin_x * 2 - rail_w - rail_gap

    frame_el = d.frame(frame_id, ox, oy, width, 400, frame_name)
    y = _draw_header(d, ox, oy, frame_id, title, subtitle, width - margin_x * 2) + 20
    layers_top = y

    for li, layer in enumerate(layers):
        nodes = layer.get("nodes", [])
        n = max(1, len(nodes))
        inner_pad = 30.0
        # Account for box size scale (ss) vs position scale (sp) so boxes never crowd band edges.
        usable_w = main_w - inner_pad * 2
        node_w = (usable_w - (n - 1) * node_gap) / n
        # Scale-safe width so box_w * ss fits inside column slot * sp
        box_w = min(node_w, node_w * (d.sp / d.ss) - 10)
        row_h = max(
            [min_node_h]
            + [
                _fit_height(
                    d,
                    nd.get("text", ""),
                    box_w,
                    nd.get("h", min_node_h),
                    nd.get("shape", "rectangle"),
                    nd.get("size", 14),
                )
                for nd in nodes
            ]
        )
        label_h = 40.0
        band_h = label_h + row_h + inner_pad

        # Outline-only band container (fill="none" so overlap checker never flags nested boxes)
        d.box(
            f"{frame_id}_band_{li}",
            ox + margin_x,
            y,
            main_w,
            band_h,
            fill="none",
            stroke=layer.get("stroke", "grey"),
            dashed=bool(layer.get("dashed", False)),
            sw=1.5,
            frame=frame_id,
            grow="pos",
        )
        if layer.get("label"):
            d.text(
                ox + margin_x + 20,
                y + 12,
                layer["label"],
                size=13,
                color=layer.get("label_color", "grey"),
                frame=frame_id,
            )

        ny = y + label_h
        for ni, nd in enumerate(nodes):
            nx = ox + margin_x + inner_pad + ni * (node_w + node_gap)
            d.box(
                nd["id"],
                nx,
                ny,
                box_w,
                row_h,
                nd.get("text", ""),
                fill=nd.get("fill", layer.get("fill", "blue")),
                shape=nd.get("shape", "rectangle"),
                size=nd.get("size", 14),
                dashed=bool(nd.get("dashed", False)),
                stroke=nd.get("stroke", "dark"),
                sw=nd.get("sw", 1),
                frame=frame_id,
            )

        y += band_h + layer_gap

    layers_bottom = y - layer_gap

    if side_rail:
        rx = ox + margin_x + main_w + rail_gap
        rail_nodes = side_rail.get("nodes", [])
        rail_inner_pad = 24.0
        r_box_w = rail_w - rail_inner_pad * 2
        ry = layers_top + 42
        for rn in rail_nodes:
            rh = _fit_height(
                d,
                rn.get("text", ""),
                r_box_w,
                rn.get("h", 96),
                rn.get("shape", "rectangle"),
                rn.get("size", 13),
            )
            d.box(
                rn["id"],
                rx + rail_inner_pad,
                ry,
                r_box_w,
                rh,
                rn.get("text", ""),
                fill=rn.get("fill", "grey"),
                shape=rn.get("shape", "rectangle"),
                size=rn.get("size", 13),
                dashed=bool(rn.get("dashed", False)),
                stroke=rn.get("stroke", "dark"),
                frame=frame_id,
            )
            ry += rh + 34
        rail_h = max(layers_bottom - layers_top, (ry - layers_top) + 12)
        d.box(
            f"{frame_id}_rail",
            rx,
            layers_top,
            rail_w,
            rail_h,
            fill="none",
            stroke="grey",
            dashed=True,
            sw=1.5,
            frame=frame_id,
            grow="pos",
        )
        if side_rail.get("label"):
            d.text(rx + 18, layers_top + 12, side_rail["label"], size=13, color="grey", frame=frame_id)
        y = max(y, layers_top + rail_h + layer_gap)

    _draw_edges(d, edges or [], frame_id)

    cur_y = y
    if legend_items:
        cur_y, _ = _draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, width)

    return _finalize_frame(d, frame_el, ox, oy, width, cur_y, mod)


# ---------------------------------------------------------------------------
# 3. Swimlane Flow (Horizontal Actor / Service Lanes)
# ---------------------------------------------------------------------------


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
    y = _draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 20

    for li, (lane, placed) in enumerate(normalized_lanes):
        step_heights = [
            _fit_height(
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

    _draw_edges(d, edges or [], frame_id)

    cur_y = y + 10
    if legend_items:
        cur_y, _ = _draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return _finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)


# ---------------------------------------------------------------------------
# 4. Data Model / ER Schema Grid
# ---------------------------------------------------------------------------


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
    y_start = _draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 22

    # Format each table as a crisp single card (header + divider + left-aligned fields)
    rendered_text: dict[str, str] = {}
    table_heights: dict[str, float] = {}
    row_heights: dict[int, float] = {}

    for r, _, tbl in placed:
        header = tbl.get("name", tbl["id"]).upper()
        fields = tbl.get("fields", [])
        lines = [header, "─" * 24, *fields] if fields else [header]
        body = "\n".join(lines)
        rendered_text[tbl["id"]] = body
        th = _fit_height(d, body, table_width, 110, "rectangle", tbl.get("size", 13))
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
        d.box(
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

    _draw_edges(d, relations or [], frame_id)

    cur_y = cy
    if legend_items:
        cur_y, _ = _draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return _finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)


__all__ = [
    "columns_arch",
    "draw_legend",
    "er_schema",
    "layered_arch",
    "swimlane_flow",
]
