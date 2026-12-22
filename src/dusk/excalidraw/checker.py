"""Build Excalidraw frame modules and validate layout (grown boxes, overlaps, frame bounds)."""

from __future__ import annotations

import dataclasses
import importlib.util
import sys
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import Any, Iterator

from dusk.excalidraw import exlib, templates
from dusk.excalidraw.exlib import Diagram
from dusk.excalidraw.templates.helpers import legend

DEFAULT_SP = 1.3
DEFAULT_SS = 1.12
DEFAULT_FS = 1.6
UI_DIR = "ui"  # the project's screens and components, inside its diagrams folder


@dataclasses.dataclass
class LayoutProblem:
    kind: str  # "overlap" | "outside_frame"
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


def check_layout(d: Diagram) -> list[LayoutProblem]:
    """Detect overlapping visible filled shapes and elements extending past their frame."""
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
            if (
                a["x"] < b["x"] + b["width"] + 8
                and b["x"] < a["x"] + a["width"] + 8
                and a["y"] < b["y"] + b["height"] + 8
                and b["y"] < a["y"] + a["height"] + 8
            ):
                out.append(LayoutProblem("overlap", names.get(a["id"]), names.get(b["id"])))

    frames = {e["id"]: e for e in d.els if e["type"] == "frame"}
    for e in d.els:
        frame = frames.get(e.get("frameId"))
        if frame and e["type"] != "arrow" and (
            e["y"] + e["height"] > frame["y"] + frame["height"] - 10
            or e["x"] + e["width"] > frame["x"] + frame["width"] - 10
        ):
            out.append(LayoutProblem("outside_frame", names.get(e["id"]), str(frame.get("name", ""))[:40]))
    return out
