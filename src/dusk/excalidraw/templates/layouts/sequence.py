"""Messages between people or services in the order they happen, read top to bottom."""

from __future__ import annotations

from typing import Any

from dusk.core.vault import VaultError
from dusk.excalidraw.exlib import Diagram, line_w, text_size
from dusk.excalidraw.templates.building_blocks import (
    LABEL_SIZE,
    draw_header,
    draw_label,
    draw_legend_row,
    draw_node,
    finalize_frame,
    fit_height,
    wrap_label,
)

BAR_W = 12.0
BAR_H = 26.0
SELF_CALL_W = 56.0
SELF_CALL_H = 62.0
BLOCK_PAD = 14.0


def _check_input(
    participants: list[dict[str, Any]], messages: list[dict[str, Any]], blocks: list[dict[str, Any]]
) -> None:
    ids = [p["id"] for p in participants]
    if not ids:
        raise VaultError("sequence_flow needs at least one participant")
    repeated = sorted({i for i in ids if ids.count(i) > 1})
    if repeated:
        raise VaultError(f"sequence_flow participant ids must be unique; repeated: {repeated}")
    for n, message in enumerate(messages):
        for end in ("src", "dst"):
            if message[end] not in ids:
                raise VaultError(
                    f"sequence_flow message {n} has unknown {end} {message[end]!r}; participants: {ids}"
                )
    for n, block in enumerate(blocks):
        if not 0 <= block["start"] <= block["end"] < len(messages):
            raise VaultError(
                f"sequence_flow block {n} covers messages {block['start']} to {block['end']}, "
                f"but messages are numbered 0 to {len(messages) - 1}"
            )
        for other in blocks[:n]:
            first, second = sorted((block, other), key=lambda b: (b["start"], -b["end"]))
            if second["start"] <= first["end"] < second["end"]:
                raise VaultError(
                    f"sequence_flow blocks {first['label']!r} and {second['label']!r} partly overlap; "
                    "put one inside the other, or make them separate"
                )


def sequence_flow(
    d: Diagram,
    ox: float,
    oy: float,
    *,
    frame_id: str = "F_sequence",
    frame_name: str = "Sequence",
    title: str,
    subtitle: str = "",
    participants: list[dict[str, Any]],
    messages: list[dict[str, Any]],
    blocks: list[dict[str, Any]] | None = None,
    legend_items: list[tuple[str, str, str, bool]] | None = None,
    mod: Any | None = None,
    participant_width: float = 300,
    participant_gap: float = 160,
    min_participant_h: float = 90,
) -> tuple[float, float]:
    """Build a sequence diagram: one lifeline per participant and one row per message.

    A message whose src and dst are the same is a self-call. A dashed message is a reply.
    Each block outlines messages `start` to `end`, counted from 0, and may sit inside another.
    """
    # Outer blocks first, so a block always comes after the ones around it.
    boxes = sorted(blocks or [], key=lambda b: (b["start"], -b["end"]))
    _check_input(participants, messages, boxes)

    index = {p["id"]: i for i, p in enumerate(participants)}
    font_px = round(LABEL_SIZE * d.fs)
    pad = 24 / d.sp
    around = [
        [j for j in range(i) if boxes[j]["start"] <= b["start"] and b["end"] <= boxes[j]["end"]]
        for i, b in enumerate(boxes)
    ]
    depth = max((len(outer) for outer in around), default=0)
    margin_x = 48.0 + depth * BLOCK_PAD

    # Labels wrap between two lifelines, so the longest single word sets the least distance.
    spacing = participant_width + participant_gap
    for m in messages:
        longest = max((line_w(word, font_px) for word in m.get("label", "").split()), default=0.0) / d.sp
        spacing = max(spacing, longest + (SELF_CALL_W + 2 * pad if m["src"] == m["dst"] else 2 * pad))

    centers = [ox + margin_x + participant_width / 2 + i * spacing for i in range(len(participants))]
    total_w = margin_x * 2 + participant_width + (len(participants) - 1) * spacing
    frame_el = d.frame(frame_id, ox, oy, total_w, 400, frame_name)
    top = draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 20
    head_h = max(
        fit_height(
            d,
            p.get("text", p["id"]),
            participant_width,
            min_participant_h,
            p.get("shape", "rectangle"),
            p.get("size", 14),
        )
        for p in participants
    )

    # Place every row first: the lifelines need to know where the last one ends.
    labels: list[str] = []
    label_h: list[float] = []
    line_y: list[float] = []
    block_top = [0.0] * len(boxes)
    block_bottom = [0.0] * len(boxes)
    y = top + head_h + 24
    for n, m in enumerate(messages):
        for i, b in enumerate(boxes):
            if b["start"] == n:
                block_top[i] = y + 10
                y = block_top[i] + text_size(b["label"], font_px)[1] / d.sp + 14
        s, t = index[m["src"]], index[m["dst"]]
        room = abs(s - t) * spacing - 2 * pad if s != t else spacing - SELF_CALL_W - 2 * pad
        label = wrap_label(m.get("label", ""), room * d.sp, font_px)
        height = (text_size(label, font_px)[1] + 6) / d.sp if label else 0.0
        labels.append(label)
        label_h.append(height)
        if s == t:
            y += 12 + max(height, SELF_CALL_H) / 2
            line_y.append(y)
            y += max(height, SELF_CALL_H) / 2 + 14
        else:
            y += height + 14
            line_y.append(y)
            y += BAR_H / 2 + 14
        for i in reversed(range(len(boxes))):
            if boxes[i]["end"] == n:
                block_bottom[i] = y
                y += 12
    foot_y = y + 16

    # Participants at both ends, joined by their lifelines.
    for p, cx in zip(participants, centers):
        ends = (p["id"], f"{frame_id}_{p['id']}_end")
        for name, box_y in zip(ends, (top, foot_y)):
            draw_node(
                d, p, cx - participant_width / 2, box_y, participant_width, head_h, frame_id, name=name
            )
        d.arrow(*ends, sides="b,t", dashed=True, color="grey", head=None, frame=frame_id)

    # Blocks, innermost first, so that each one can be made wide enough for those inside it.
    left = [0.0] * len(boxes)
    right = [0.0] * len(boxes)
    for i in reversed(range(len(boxes))):
        b = boxes[i]
        inside = range(b["start"], b["end"] + 1)
        used = [index[messages[n][end]] for n in inside for end in ("src", "dst")]
        left[i] = centers[min(used)] - participant_width / 2 - 10
        right[i] = centers[max(used)] + participant_width / 2 + 10
        for n in inside:
            m = messages[n]
            if m["src"] == m["dst"]:
                reach = SELF_CALL_W + (text_size(labels[n], font_px)[0] + 16) / d.sp + 24
                right[i] = max(right[i], centers[index[m["src"]]] + reach)
        for j in range(i + 1, len(boxes)):
            if i in around[j]:
                left[i] = min(left[i], left[j] - BLOCK_PAD)
                right[i] = max(right[i], right[j] + BLOCK_PAD)
        right[i] = max(right[i], left[i] + (text_size(b["label"], font_px)[0] + 40) / d.sp)
    for i, b in enumerate(boxes):
        color = b.get("color", "grey")
        d.box(
            f"{frame_id}_block{i}",
            left[i],
            block_top[i],
            right[i] - left[i],
            block_bottom[i] - block_top[i],
            fill="none",
            stroke=color,
            frame=frame_id,
            grow="pos",
        )
        draw_label(
            d,
            f"{frame_id}_block{i}",
            (left[i] + 12) * d.sp,
            (block_top[i] + 5) * d.sp,
            b["label"],
            font_px,
            color,
            frame_id,
        )

    # Each message joins two small bars. They keep it attached when someone moves it by hand.
    for n, m in enumerate(messages):
        s, t = index[m["src"]], index[m["dst"]]
        color = m.get("color", "dark")
        bar_h = SELF_CALL_H if s == t else BAR_H
        names = [f"{frame_id}_m{n}_src", f"{frame_id}_m{n}_dst"][: 1 if s == t else 2]
        for name, who in zip(names, (s, t)):
            d.box(
                name,
                centers[who] - BAR_W / 2,
                line_y[n] - bar_h / 2,
                BAR_W,
                bar_h,
                fill="grey",
                frame=frame_id,
                grow="pos",
            )
        turn = centers[s] + SELF_CALL_W
        d.arrow(
            names[0],
            names[-1],
            sides="r:0.2,r:0.8" if s == t else ("r,l" if s < t else "l,r"),
            via=[(turn, 0), (turn, 0)] if s == t else None,
            dashed=bool(m.get("dashed", False)),
            color=color,
            sw=m.get("sw", 1),
            frame=frame_id,
        )
        if not labels[n]:
            continue
        if s == t:
            x_px = (turn + 6) * d.sp
            y_px = (line_y[n] - label_h[n] / 2) * d.sp
        else:
            x_px = (centers[s] + centers[t]) / 2 * d.sp - (text_size(labels[n], font_px)[0] + 16) / 2
            y_px = (line_y[n] - label_h[n] - 4) * d.sp
        draw_label(d, f"{frame_id}_m{n}", x_px, y_px, labels[n], font_px, color, frame_id)

    cur_y = foot_y + head_h + 30
    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)
