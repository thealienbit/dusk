"""Questions that branch into answers until each path reaches an outcome."""

from __future__ import annotations

from typing import Any

from dusk.common.errors import DuskError
from dusk.excalidraw.exlib import Diagram, line_w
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


def _flatten(root: dict[str, Any]) -> list[tuple[dict[str, Any], int]]:
    """Return every node with its depth, parents before children."""
    out: list[tuple[dict[str, Any], int]] = []
    seen: set[str] = set()
    todo = [(root, 0)]
    while todo:
        node, depth = todo.pop(0)
        if node["id"] in seen:
            raise DuskError(
                f"decision_tree id {node['id']!r} is used twice; each node has one parent, "
                "so repeat an outcome under a new id"
            )
        seen.add(node["id"])
        out.append((node, depth))
        for answer in node.get("answers", []):
            if "to" not in answer:
                raise DuskError(f"decision_tree answer {answer.get('label', '')!r} of {node['id']!r} needs a 'to'")
            todo.append((answer["to"], depth + 1))
    return out


def decision_tree(
    d: Diagram,
    ox: float,
    oy: float,
    *,
    frame_id: str = "F_decision",
    frame_name: str = "Decision Tree",
    title: str,
    subtitle: str = "",
    root: dict[str, Any],
    legend_items: list[tuple[str, str, str, bool]] | None = None,
    mod: Any | None = None,
    question_width: float = 380,
    outcome_width: float = 290,
    gap: float = 60,
) -> tuple[float, float]:
    """Build a decision tree from the top down.

    A node with `answers` is a question, drawn as a diamond. A node without them is an outcome.
    """
    nodes = _flatten(root)
    font_px = round(LABEL_SIZE * d.fs)
    margin_x = 48.0

    def width(node: dict[str, Any]) -> float:
        # A diamond only has room for text in its middle, so a long word needs a wider one.
        if not node.get("answers"):
            return outcome_width
        words = node.get("text", "").split()
        longest = max((line_w(word, round(node.get("size", 14) * d.fs)) for word in words), default=0.0)
        return max(question_width, longest / 0.6 / d.ss + 10)

    def shape(node: dict[str, Any]) -> str:
        return node.get("shape", "diamond" if node.get("answers") else "rectangle")

    # The space each branch needs: its own box, or its children side by side.
    span: dict[str, float] = {}
    labels: dict[str, str] = {}
    for node, _ in reversed(nodes):
        below = 0.0
        for answer in node.get("answers", []):
            child = answer["to"]["id"]
            labels[child] = wrap_label(answer.get("label", ""), outcome_width * d.sp, font_px)
            span[child] = max(span[child], label_px(labels[child], font_px)[0] / d.sp + 16)
            below += span[child]
        span[node["id"]] = max(width(node) + gap, below)

    depths = 1 + max(depth for _, depth in nodes)
    row_h = [0.0] * depths
    label_h = [0.0] * depths
    height: dict[str, float] = {}
    for node, depth in nodes:
        least = 150 if node.get("answers") else 96
        text = node.get("text", node["id"])
        height[node["id"]] = fit_height(d, text, width(node), least, shape(node), node.get("size", 14))
        row_h[depth] = max(row_h[depth], height[node["id"]])
        if labels.get(node["id"]):
            label_h[depth] = max(label_h[depth], label_px(labels[node["id"]], font_px)[1] / d.sp)

    total_w = max(margin_x * 2 + span[root["id"]], 900.0)
    frame_el = d.frame(frame_id, ox, oy, total_w, 400, frame_name)
    y = draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 20
    row_y = []
    for depth in range(depths):
        y += label_h[depth] + 86 if depth else 0
        row_y.append(y)
        y += row_h[depth]

    center = {root["id"]: ox + total_w / 2}
    for node, depth in nodes:
        cx, h = center[node["id"]], height[node["id"]]
        fill = "yellow" if node.get("answers") else "green"
        box_y = row_y[depth] + (row_h[depth] - h) / 2
        draw_node(d, node, cx - width(node) / 2, box_y, width(node), h, frame_id, fill=fill, shape=shape(node))
        children = [answer["to"]["id"] for answer in node.get("answers", [])]
        x = cx - sum(span[c] for c in children) / 2
        for child in children:
            center[child] = x + span[child] / 2
            x += span[child]

    for node, depth in nodes:
        for answer in node.get("answers", []):
            child = answer["to"]["id"]
            branch_y = row_y[depth] + row_h[depth] + 26
            color = answer.get("color", "dark")
            straight = abs(center[node["id"]] - center[child]) < 0.01
            d.arrow(
                node["id"],
                child,
                sides="b,t",
                via=None if straight else [(0, branch_y), (0, branch_y)],
                dashed=bool(answer.get("dashed", False)),
                color=color,
                frame=frame_id,
            )
            if labels[child]:
                w, _ = label_px(labels[child], font_px)
                x_px = center[child] * d.sp - w / 2
                draw_label(d, f"{frame_id}_{child}", x_px, (branch_y + 10) * d.sp, labels[child], font_px, color, frame_id)

    cur_y = y + 40
    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)
