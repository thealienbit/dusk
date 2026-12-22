"""Architecture in layers, stacked top to bottom, with an optional side rail."""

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
    y = draw_header(d, ox, oy, frame_id, title, subtitle, width - margin_x * 2) + 20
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
                fit_height(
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
            rh = fit_height(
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

    draw_edges(d, edges or [], frame_id)

    cur_y = y
    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, width)

    return finalize_frame(d, frame_el, ox, oy, width, cur_y, mod)
