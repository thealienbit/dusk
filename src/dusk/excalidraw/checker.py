"""Build Excalidraw frame modules and validate layout (grown boxes, overlaps, frame bounds)."""

from __future__ import annotations

import dataclasses
import importlib.util
import math
import sys
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import Any, Iterator

from dusk.excalidraw import exlib, templates
from dusk.excalidraw.exlib import WIDTH_FUDGE, Diagram, line_w
from dusk.excalidraw.templates.helpers import legend

DEFAULT_SP = 1.3
DEFAULT_SS = 1.12
DEFAULT_FS = 1.6
EDGE = 4.0  # pixels that an arrow or text may reach across the edge of a box
UI_DIR = "ui"  # the project's screens and components, inside its diagrams folder

Point = tuple[float, float]


@dataclasses.dataclass
class LayoutProblem:
    # "overlap" | "outside_frame" | "arrow_through_box" | "text_outside_box" | "label_on_box"
    kind: str
    element: str | None
    other: str | None

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@contextmanager
def _module_import_env(diagrams_dir: Path) -> Iterator[None]:
    """Allow diagram modules to import sibling helpers and shorthand `exlib`/`legend`/`templates`."""
    added_path = str(diagrams_dir)
    shorthands = {
        "exlib": exlib,
        "legend": legend,
        "templates": templates,
    }
    previous_mods: dict[str, ModuleType | None] = {}
    for name, mod in shorthands.items():
        previous_mods[name] = sys.modules.get(name)
        if name not in sys.modules:
            sys.modules[name] = mod

    inserted = False
    if added_path not in sys.path:
        sys.path.insert(0, added_path)
        inserted = True
    try:
        yield
    finally:
        if inserted and added_path in sys.path:
            sys.path.remove(added_path)
        for name, prev in previous_mods.items():
            if prev is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = prev


def load_frame_module(diagrams_dir: Path, module_name: str) -> ModuleType:
    """Load a Python frame module fresh from disk so edits are always picked up."""
    module_path = diagrams_dir / f"{module_name}.py"
    if not module_path.is_file():
        raise FileNotFoundError(f"diagram module not found: {module_path}")
    unique_name = f"_dusk_diagram_{module_name}"
    spec = importlib.util.spec_from_file_location(unique_name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load diagram module: {module_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[unique_name] = mod
    with _module_import_env(diagrams_dir):
        spec.loader.exec_module(mod)
    return mod


def build_diagram(
    diagrams_dir: Path,
    module_names: list[str],
    sp: float = DEFAULT_SP,
    ss: float = DEFAULT_SS,
    fs: float = DEFAULT_FS,
    seed: int = 42,
) -> Diagram:
    """Execute one or more frame modules in sequence and return the assembled Diagram."""
    exlib.random.seed(seed)
    d = Diagram(sp=sp, ss=ss, fs=fs, ui_dir=diagrams_dir / UI_DIR)
    y = 0.0
    loaded_names: list[str] = []
    with _module_import_env(diagrams_dir):
        try:
            for name in module_names:
                mod = load_frame_module(diagrams_dir, name)
                loaded_names.append(mod.__name__)
                if not hasattr(mod, "build"):
                    raise ValueError(f"diagram module {name!r} has no build(d, ox, oy) function")
                result = mod.build(d, 0, y)
                if (
                    isinstance(result, tuple)
                    and len(result) == 2
                    and isinstance(result[1], (int, float))
                ):
                    height = float(result[1])
                else:
                    height = float(getattr(mod, "H", 1200))
                y += height + 200
        finally:
            for mod_name in loaded_names:
                sys.modules.pop(mod_name, None)
    return d


def _passes_through(points: list[Point], shape: dict[str, Any]) -> bool:
    """Whether a path goes through a shape. Touching its edge, where arrows start and end, is fine."""
    half_w, half_h = shape["width"] / 2 - EDGE, shape["height"] / 2 - EDGE
    if half_w <= 0 or half_h <= 0:
        return False
    mid_x, mid_y = shape["x"] + shape["width"] / 2, shape["y"] + shape["height"] / 2
    # Move and scale everything so that the shape reaches from -1 to 1.
    path = [((x - mid_x) / half_w, (y - mid_y) / half_h) for x, y in points]
    if shape["type"] == "diamond":
        path = [(x + y, x - y) for x, y in path]  # turns the diamond into a square
    return any(
        _enters_circle(a, b) if shape["type"] == "ellipse" else _enters_square(a, b) for a, b in zip(path, path[1:])
    )


def _enters_circle(a: Point, b: Point) -> bool:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    nearest = max(0.0, min(1.0, -(a[0] * dx + a[1] * dy) / length)) if length else 0.0
    return math.hypot(a[0] + nearest * dx, a[1] + nearest * dy) < 1


def _enters_square(a: Point, b: Point) -> bool:
    first, last = 0.0, 1.0  # the part of the line that is inside, as fractions of its length
    for start, step in ((a[0], b[0] - a[0]), (a[1], b[1] - a[1])):
        if step == 0:
            if abs(start) >= 1:
                return False
            continue
        one, other = (-1 - start) / step, (1 - start) / step
        first, last = max(first, min(one, other)), min(last, max(one, other))
    return first < last


def _reach_outside(text: dict[str, Any], box: dict[str, Any]) -> float:
    """Return how many pixels of a text stick out of a box that it is partly in, or 0."""
    # line_w leaves room for wide letters. Without that room, only real overflow counts.
    w = max(line_w(line.rstrip(), text["fontSize"]) for line in text["text"].split("\n")) / WIDTH_FUDGE
    spare = text["width"] - w
    x = text["x"] + {"center": spare / 2, "right": spare}.get(text["textAlign"], 0.0)
    y, h = text["y"], text["height"]
    right, bottom = box["x"] + box["width"], box["y"] + box["height"]
    if min(right - x, x + w - box["x"], bottom - y, y + h - box["y"]) <= EDGE:
        return 0.0
    return max(box["x"] - x, x + w - right, box["y"] - y, y + h - bottom, 0.0)


def _check_arrows_and_text(d: Diagram, shapes: list[dict[str, Any]]) -> list[LayoutProblem]:
    out: list[LayoutProblem] = []
    names = {e["id"]: name for name, e in d.by_id.items()}
    order = {e["id"]: n for n, e in enumerate(d.els)}
    labels = {e["id"] for name, e in d.by_id.items() if name.startswith("lbl_")}

    def near(e: dict[str, Any]) -> list[dict[str, Any]]:
        return [s for s in shapes if e["frameId"] in (None, s["frameId"])]

    for e in d.els:
        if e["type"] == "arrow":
            points = [(e["x"] + x, e["y"] + y) for x, y in e["points"]]
            ends = [names.get(e[end]["elementId"], "?") for end in ("startBinding", "endBinding")]
            plain = not (e["startArrowhead"] or e["endArrowhead"])
            for s in near(e):
                # A plain line may pass behind a box, as the lifelines of sequence_flow do.
                if _passes_through(points, s) and not (plain and order[e["id"]] < order[s["id"]]):
                    out.append(LayoutProblem("arrow_through_box", " -> ".join(ends), names.get(s["id"])))
        elif e["type"] == "text" and e["containerId"] not in labels:
            for s in near(e):
                if _reach_outside(e, s) > EDGE:
                    out.append(LayoutProblem("text_outside_box", _short(e["text"]), names.get(s["id"])))
        elif e["id"] in labels:
            text = next((t["text"] for t in d.els if t.get("containerId") == e["id"]), "")
            for s in near(e):
                if _overlap(e, s, -1):
                    out.append(LayoutProblem("label_on_box", _short(text), names.get(s["id"])))
    return out


def _short(text: str) -> str:
    return " ".join(text.split())[:40]


def _overlap(a: dict[str, Any], b: dict[str, Any], gap: float) -> bool:
    """Whether two boxes are closer together than `gap`."""
    return (
        a["x"] < b["x"] + b["width"] + gap
        and b["x"] < a["x"] + a["width"] + gap
        and a["y"] < b["y"] + b["height"] + gap
        and b["y"] < a["y"] + a["height"] + gap
    )


def check_layout(d: Diagram) -> list[LayoutProblem]:
    """Find what makes a drawing hard to read.

    That is boxes that overlap, elements outside their frame, arrows through boxes, text that
    sticks out of its box, and arrow labels on top of a box.
    """
    shapes = [
        e
        for e in d.els
        if e["type"] in ("rectangle", "ellipse", "diamond", "iframe")
        and e["strokeColor"] != "transparent"
        and e["backgroundColor"] != "transparent"
    ]
    out: list[LayoutProblem] = []
    names = {v["id"]: k for k, v in d.by_id.items()}
    for i, a in enumerate(shapes):
        for b in shapes[i + 1 :]:
            if a["frameId"] != b["frameId"]:
                continue
            if _overlap(a, b, 8):
                out.append(LayoutProblem("overlap", names.get(a["id"]), names.get(b["id"])))

    frames = {e["id"]: e for e in d.els if e["type"] == "frame"}
    for e in d.els:
        frame = frames.get(e.get("frameId"))
        if frame and e["type"] != "arrow" and (
            e["y"] + e["height"] > frame["y"] + frame["height"] - 10
            or e["x"] + e["width"] > frame["x"] + frame["width"] - 10
        ):
            out.append(LayoutProblem("outside_frame", names.get(e["id"]), str(frame.get("name", ""))[:40]))
    return out + _check_arrows_and_text(d, shapes)
