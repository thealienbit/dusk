"""Generic step-flow card helpers for Excalidraw frames."""

from __future__ import annotations

from typing import Any

from dusk.excalidraw.exlib import Diagram, text_size, wrap

SP = 1.3
FS = 1.6

KIND: dict[str, tuple[str, str, bool, str]] = {
    "trigger": ("cyan", "teal", False, "Trigger / event"),
    "read": ("grey", "dark", False, "Read / fetch"),
    "compute": ("green", "green", False, "Compute / decide / check"),
    "draft": ("yellow", "dark", False, "Draft (no side effects)"),
    "gate": ("orange", "orange", True, "Human approval"),
    "act": ("teal", "teal", False, "Execute / mutate"),
    "watch": ("pink", "violet", False, "Watch / follow up"),
    "outcome": ("white", "dark", False, "Result to user"),
}

STEP_FONT = 22
PAD = 30
GAP = 56


def _need(text: str, w: float, size: float, pad: float = 22) -> float:
    t = wrap(text, w - 2 * pad, size)
    return text_size(t, size)[1] + 40


def step(
    d: Diagram,
    frame_id: str,
    name: str,
    x: float,
    y: float,
    w: float,
    h: float,
    kind: str,
    text: str,
    size: float = STEP_FONT,
    kinds: dict[str, tuple[str, str, bool, str]] | None = None,
) -> dict[str, Any]:
    palette = kinds or KIND
    fill, stroke, dashed, _ = palette[kind]
    return d.box(
        name,
        x,
        y,
        w,
        h,
        text,
        fill=fill,
        stroke=stroke,
        dashed=dashed,
        sw=2 if kind == "gate" else 1,
        size=size,
        raw=True,
        frame=frame_id,
    )


def card(
    d: Diagram,
    frame_id: str,
    key: str,
    x: float,
    y: float,
    w: float,
    title: str,
    ask: str,
    steps: list[tuple[str, str]],
    footer: str,
    branches: list[tuple[str, str]] | None = None,
    back: tuple[int, int, str] | None = None,
    kinds: dict[str, tuple[str, str, bool, str]] | None = None,
) -> float:
    d.text(x + PAD, y + 24, title, size=32, raw=True, frame=frame_id)
    d.text(x + PAD, y + 76, ask, size=21, color="grey", w=w - 2 * PAD, raw=True, frame=frame_id)
    n = len(steps)
    sw = (w - 2 * PAD - (n - 1) * GAP) / n
    sh = max([170.0] + [_need(t, sw, STEP_FONT) for _, t in steps])
    sy = y + 175
    names: list[str] = []
    for i, (kind, text) in enumerate(steps):
        nm = f"{key}_s{i}"
        step(d, frame_id, nm, x + PAD + i * (sw + GAP), sy, sw, sh, kind, text, kinds=kinds)
        names.append(nm)
    for a, b in zip(names, names[1:]):
        d.arrow(a, b, sides="r,l", frame=frame_id)
    if back:
        i, j, label = back
        d.arrow(
            names[i],
            names[j],
            label=label,
            sides="t,t",
            via=[(0, (sy - 34) / SP), (0, (sy - 34) / SP)],
            dashed=True,
            color="orange",
            size=12,
            frame=frame_id,
        )
    bottom = sy + sh
    if branches:
        by = bottom + 80
        bh = max([130.0] + [_need(t, sw, STEP_FONT) for _, t in branches])
        right = x + w - PAD
        for k, (kind, text) in enumerate(branches):
            bx = right - (len(branches) - k) * sw - (len(branches) - 1 - k) * GAP
            nm = f"{key}_b{k}"
            step(d, frame_id, nm, bx, by, sw, bh, kind, text, kinds=kinds)
            d.arrow(names[-1], nm, sides="b,t", frame=frame_id)
        bottom = by + bh
    fy = bottom + 40
    fh = _need(footer, w - 2 * PAD, 21) + 4
    d.box(
        f"{key}_foot",
        x + PAD,
        fy,
        w - 2 * PAD,
        fh,
        footer,
        fill="white",
        stroke="grey",
        size=21,
        align="left",
        raw=True,
        frame=frame_id,
    )
    end = fy + fh + PAD
    d.box(f"{key}_card", x, y, w, end - y, fill="none", stroke="grey", sw=2, raw=True, frame=frame_id)
    return end


def card_legend(
    d: Diagram,
    frame_id: str,
    x: float,
    y: float,
    prefix: str,
    kinds: dict[str, tuple[str, str, bool, str]] | None = None,
) -> float:
    palette = kinds or KIND
    d.text(x, y, "LEGEND", size=24, color="grey", raw=True, frame=frame_id)
    for i, (_, (fill, stroke, dashed, label)) in enumerate(palette.items()):
        d.box(
            f"{prefix}_leg{i}",
            x + i * 460,
            y + 44,
            430,
            80,
            label,
            fill=fill,
            stroke=stroke,
            dashed=dashed,
            size=19,
            raw=True,
            frame=frame_id,
        )
    return y + 44 + 80


def cards_frame(
    d: Diagram,
    mod: Any,
    ox: float,
    oy: float,
    frame_id: str,
    frame_name: str,
    heading: str,
    intro: str,
    cards: list[dict[str, Any]],
    kinds: dict[str, tuple[str, str, bool, str]] | None = None,
) -> None:
    w = mod.W
    fr = d.frame(frame_id, ox, oy, w, 100, frame_name)
    x0, y0 = ox * SP, oy * SP
    d.text(x0 + 52, y0 + 39, heading, size=46, raw=True, frame=frame_id)
    d.text(x0 + 52, y0 + 110, intro, size=24, color="grey", w=w * SP - 160, raw=True, frame=frame_id)
    y = y0 + 200
    cw = w * SP - 52 - 60
    for i, c in enumerate(cards):
        y = card(d, frame_id, f"{frame_id}{i}", x0 + 52, y, cw, kinds=kinds, **c) + 50
    y = card_legend(d, frame_id, x0 + 52, y + 10, frame_id, kinds=kinds) + 60
    fr["height"] = y - y0
    mod.H = fr["height"] / SP
