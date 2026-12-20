"""Configurable legend row helper for architecture and flow frames."""

from __future__ import annotations

from typing import Callable

from dusk.excalidraw.exlib import Diagram

DEFAULT_LEGEND: list[tuple[str, str, str, bool]] = [
    ("Service / API / sync", "blue", "rectangle", False),
    ("Worker / engine step", "green", "rectangle", False),
    ("Human gate / decision", "orange", "rectangle", False),
    ("External system", "violet", "ellipse", False),
    ("Table / data / config", "grey", "rectangle", False),
    ("Scheduler / trigger", "cyan", "rectangle", False),
    ("Consumers / notes", "yellow", "rectangle", False),
    ("Gap / risk", "red", "rectangle", True),
    ("Not built / in flight", "grey", "rectangle", True),
]


def legend(
    d: Diagram,
    X: Callable[[float], float],
    Y: Callable[[float], float],
    frame_id: str,
    y: float,
    prefix: str,
    items: list[tuple[str, str, str, bool]] | None = None,
) -> None:
    d.text(X(40), Y(y), "LEGEND", size=16, color="grey", frame=frame_id)
    entries = items or DEFAULT_LEGEND
    for i, (label, color, shape, dashed) in enumerate(entries):
        d.box(
            f"{prefix}_l{i}",
            X(40 + i * 322),
            Y(y + 35),
            300,
            64,
            label,
            fill=color,
            shape=shape,
            size=13,
            dashed=dashed,
            stroke="grey" if dashed and color == "grey" else "dark",
            frame=frame_id,
        )
