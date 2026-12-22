"""Where things run: nodes inside zones, zones inside other zones, and what talks to what."""

from __future__ import annotations

from collections.abc import Callable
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

PAD = 34.0
HEAD = 46.0  # room for the name; also used at the bottom, so that neighbouring zones line up


def _all_nodes(zones: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for z in zones:
        out += z.get("nodes", []) + _all_nodes(z.get("zones", []))
    return out


def _check_input(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> None:
    ids = [n["id"] for n in nodes]
    if not ids:
        raise VaultError("deployment_map needs at least one node inside its zones")
    repeated = sorted({i for i in ids if ids.count(i) > 1})
    if repeated:
        raise VaultError(f"deployment_map node ids must be unique; repeated: {repeated}")
    for n, edge in enumerate(edges):
        for end in ("src", "dst"):
            if edge[end] not in ids:
                raise VaultError(
                    f"deployment_map edge {n} has unknown {end} {edge[end]!r}; edges join nodes, not zones: {ids}"
                )


class _Zone:
    """A zone with its size worked out from the inside, then placed from the outside."""

    def __init__(
        self, spec: dict[str, Any], node_w: float, node_h: float, grow: float, name_w: Callable[[str], float]
    ) -> None:
        self.spec = spec
        self.node_w, self.node_h = node_w, node_h
        nodes = spec.get("nodes", [])
        self.zones = [_Zone(z, node_w, node_h, grow, name_w) for z in spec.get("zones", [])]
        if nodes and self.zones:
            self.zones.insert(0, _Zone({"nodes": nodes}, node_w, node_h, grow, name_w))
        self.nodes = [] if self.zones else nodes
        self.across = spec.get("direction", "row" if self.zones else "column") == "row"
        self.gap = (90.0 if self.zones else 76.0 if not self.across else 120.0) * grow
        self.framed = bool(spec.get("label"))
        sizes = [(z.w, z.h) for z in self.zones] or [(node_w, node_h)] * len(self.nodes) or [(node_w, 0.0)]
        along = sum(s[0 if self.across else 1] for s in sizes) + self.gap * (len(sizes) - 1)
        widest = max(s[1 if self.across else 0] for s in sizes)
        self.inner = (along, widest) if self.across else (widest, along)
        self.w = max(self.inner[0] + 2 * PAD, name_w(spec["label"])) if self.framed else self.inner[0]
        self.h = self.inner[1] + (2 * HEAD if self.framed else 0)

    def put(self, x: float, y: float, w: float, h: float, out: Placement, outlines: list[Any], sp: float) -> None:
        """Take up the given area, which may be larger than needed, with the content in its middle."""
        if self.framed:
            outlines.append((self.spec, Rect(x * sp, y * sp, w * sp, h * sp)))
            x, y, w, h = x + PAD, y + HEAD, w - 2 * PAD, h - 2 * HEAD
        cx = x + (w - self.inner[0]) / 2
        cy = y + (h - self.inner[1]) / 2
        for zone in self.zones:
            if self.across:
                zone.put(cx, y, zone.w, h, out, outlines, sp)
                cx += zone.w + self.gap
            else:
                zone.put(x, cy, w, zone.h, out, outlines, sp)
                cy += zone.h + self.gap
        for node in self.nodes:
            out.boxes[node["id"]] = Rect(cx * sp, cy * sp, self.node_w * sp, self.node_h * sp)
            if node.get("shape", "rectangle") != "rectangle":
                out.one_port.add(node["id"])
            if self.across:
                cx += self.node_w + self.gap
            else:
                cy += self.node_h + self.gap


def deployment_map(
    d: Diagram,
    ox: float,
    oy: float,
    *,
    frame_id: str = "F_deploy",
    frame_name: str = "Deployment",
    title: str,
    subtitle: str = "",
    zones: list[dict[str, Any]],
    edges: list[dict[str, Any]] | None = None,
    legend_items: list[tuple[str, str, str, bool]] | None = None,
    mod: Any | None = None,
    direction: str = "row",
    node_width: float = 270,
    min_node_h: float = 96,
) -> tuple[float, float]:
    """Build a deployment or network map, with arrows that go around the nodes.

    Zones sit side by side and their nodes are stacked, unless `direction` says otherwise. A zone
    without a label has no outline, for things that are outside. Gaps widen when arrows need room.
    """
    edges = edges or []
    nodes = _all_nodes(zones)
    _check_input(nodes, edges)
    font_px = round(LABEL_SIZE * d.fs)
    margin_x = 48.0
    # One height for all, so that arrows between neighbours stay straight.
    node_h = max(
        fit_height(d, n.get("text", n["id"]), node_width, min_node_h, n.get("shape", "rectangle"), n.get("size", 14))
        for n in nodes
    )

    outlines: list[tuple[dict[str, Any], Rect]] = []

    def name_patch(spec: dict[str, Any], area: Rect) -> Rect:
        return Rect(area.x + 16, area.y + 8, *label_px(spec["label"], font_px))

    def name_width(label: str) -> float:
        return (label_px(label, font_px)[0] + 32) / d.sp

    def arrange(grow: float) -> Placement:
        outlines.clear()
        place = Placement({})
        whole = _Zone({"zones": zones, "direction": direction}, node_width, node_h, grow, name_width)
        whole.put(0, 0, whole.w, whole.h, place, outlines, d.sp)
        place.borders = [area for _, area in outlines]
        place.keep_clear = [name_patch(spec, area) for spec, area in outlines]
        return place

    labels = [wrap_label(e.get("label", ""), 200, font_px) for e in edges]
    place, routes, factor = place_and_route(
        arrange, edges, [label_px(text, font_px) if text else None for text in labels]
    )
    arrange(factor)  # `outlines` must match the placement that was chosen

    area = bounds(place, routes)
    total_w = max(margin_x * 2 + area.w / d.sp, 900.0)
    frame_el = d.frame(frame_id, ox, oy, total_w, 400, frame_name)
    top = draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 20
    dx, dy = (ox + margin_x) * d.sp - area.x, top * d.sp - area.y

    for n, (spec, rect) in enumerate(outlines):
        color = spec.get("color", "grey")
        d.box(
            f"{frame_id}_zone{n}",
            rect.x + dx,
            rect.y + dy,
            rect.w,
            rect.h,
            fill="none",
            stroke=color,
            dashed=bool(spec.get("dashed", False)),
            sw=spec.get("sw", 1),
            frame=frame_id,
            raw=True,
        )
        patch = name_patch(spec, rect)
        draw_label(d, f"{frame_id}_zone{n}", patch.x + dx, patch.y + dy, spec["label"], font_px, color, frame_id)
    for node in nodes:
        x, y, w, h = place.boxes[node["id"]]
        draw_node(d, node, (x + dx) / d.sp, (y + dy) / d.sp, w / d.sp, h / d.sp, frame_id)

    draw_routes(d, edges, routes, labels, dx, dy, font_px, frame_id)

    cur_y = top + area.h / d.sp + 40
    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)
