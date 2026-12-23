"""Excalidraw scene builder -> Obsidian `.excalidraw.md` (uncompressed JSON) or `.excalidraw`.

Layout is explicit (x, y, w, h); arrows bind cleanly to element edges.
"""

from __future__ import annotations

import json
import math
import random
import string
from pathlib import Path
from typing import Any

from dusk.common.errors import DuskError
from dusk.excalidraw.components import build_page

random.seed(42)

FILL = {
    "blue": "#a5d8ff",
    "green": "#b2f2bb",
    "yellow": "#ffec99",
    "red": "#ffc9c9",
    "violet": "#d0bfff",
    "orange": "#ffd8a8",
    "grey": "#e9ecef",
    "cyan": "#99e9f2",
    "pink": "#eebefa",
    "teal": "#96f2d7",
    "white": "#ffffff",
    "none": "transparent",
}
STROKE = {
    "dark": "#1e1e1e",
    "blue": "#1971c2",
    "green": "#2f9e44",
    "red": "#e03131",
    "orange": "#f08c00",
    "violet": "#6741d9",
    "grey": "#868e96",
    "teal": "#0c8599",
}
DIGITS = string.digits + string.ascii_uppercase + string.ascii_lowercase
FONT = 2  # Helvetica
LINE_H = 1.25
CHAR_W = 0.5  # avg glyph width / font size (Helvetica)
WIDTH_FUDGE = 1.12


def _id(n: int = 8) -> str:
    return "".join(random.choice(string.ascii_letters + string.digits) for _ in range(n))


def _order_key(n: int) -> str:
    """Return the key that Excalidraw itself gives the element at place n: a0, a1, ... az, b00, b01, ...

    Its editor adds missing keys when it opens a drawing, and that counts as an edit.
    """
    width = 1
    while n >= len(DIGITS) ** width:
        n -= len(DIGITS) ** width
        width += 1
    key = ""
    for _ in range(width):
        n, digit = divmod(n, len(DIGITS))
        key = DIGITS[digit] + key
    return string.ascii_lowercase[width - 1] + key


def _base(t: str, x: float, y: float, w: float, h: float, **kw: Any) -> dict[str, Any]:
    e: dict[str, Any] = {
        "id": kw.pop("id", None) or _id(),
        "type": t,
        "x": x,
        "y": y,
        "width": w,
        "height": h,
        "angle": 0,
        "strokeColor": STROKE["dark"],
        "backgroundColor": "transparent",
        "fillStyle": "solid",
        "strokeWidth": 1,
        "strokeStyle": "solid",
        "roughness": 0,
        "opacity": 100,
        "groupIds": [],
        "frameId": None,
        "roundness": None,
        "seed": random.randint(1, 2**31),
        "version": 1,
        "versionNonce": random.randint(1, 2**31),
        "isDeleted": False,
        "boundElements": [],
        "updated": 1760600000000,
        "link": None,
        "locked": False,
    }
    e.update(kw)
    return e


def _cw(c: str) -> float:
    if c.isupper() or c in "MW@%":
        return 0.67
    if c.isdigit():
        return 0.56
    if c in " ·|.,:;'`!ilIjtf()[]{}/\\-":
        return 0.3
    if c in "→←↔≈≥≤①②③④•":
        return 0.9
    return 0.53


def line_w(line: str, size: float) -> float:
    return sum(_cw(c) for c in line) * size * WIDTH_FUDGE


def text_size(text: str, size: float) -> tuple[float, float]:
    lines = text.split("\n")
    w = max(line_w(line, size) for line in lines)
    h = len(lines) * size * LINE_H
    return w, h


def wrap(text: str, width_px: float, size: float) -> str:
    out: list[str] = []
    for para in text.split("\n"):
        if not para.strip():
            out.append("")
            continue
        indent = para[: len(para) - len(para.lstrip())]
        cur = ""
        for word in para.lstrip().split(" "):
            cand = (cur + " " + word) if cur else indent + word
            if line_w(cand, size) <= width_px or not cur:
                cur = cand
            else:
                out.append(cur)
                cur = indent + word
        out.append(cur)
    return "\n".join(out)


class Diagram:
    def __init__(self, sp: float = 1.0, ss: float = 1.0, fs: float = 1.0, ui_dir: Path | None = None) -> None:
        self.sp, self.ss, self.fs = sp, ss, fs  # position, size, font scale
        self.ui_dir = ui_dir  # where `html` finds the project's screens and components
        self.grown: list[tuple[str, int, int]] = []
        self.els: list[dict[str, Any]] = []
        self.by_id: dict[str, dict[str, Any]] = {}
        self.texts: list[tuple[str, str]] = []  # (id, text) for Text Elements section

    def _add(self, e: dict[str, Any], name: str | None = None) -> dict[str, Any]:
        self.els.append(e)
        self.by_id[name or e["id"]] = e
        return e

    def _fid(self, frame: str | None) -> str | None:
        return self.by_id[frame]["id"] if frame else None

    # ---- primitives -------------------------------------------------------
    def text(
        self,
        x: float,
        y: float,
        text: str,
        size: float = 16,
        color: str = "dark",
        align: str = "left",
        w: float | None = None,
        id: str | None = None,
        bold: bool = False,
        frame: str | None = None,
        raw: bool = False,
    ) -> dict[str, Any]:
        if not raw:
            x, y = x * self.sp, y * self.sp
            w = w * self.sp if w is not None else None
            size = round(size * (1.15 if size >= 30 else self.fs))
        if w is not None:
            text = wrap(text, w, size)
        tw, th = text_size(text, size)
        name, eid = id, _id()
        e = _base(
            "text",
            x,
            y,
            w or tw,
            th,
            id=eid,
            strokeColor=STROKE.get(color, color),
            text=text,
            originalText=text,
            fontSize=size,
            fontFamily=FONT,
            textAlign=align,
            verticalAlign="top",
            containerId=None,
            lineHeight=LINE_H,
            autoResize=w is None,
            frameId=self._fid(frame),
        )
        self.texts.append((e["id"], text))
        return self._add(e, name)

    def box(
        self,
        id: str,
        x: float,
        y: float,
        w: float,
        h: float,
        text: str = "",
        fill: str = "blue",
        shape: str = "rectangle",
        size: float = 16,
        dashed: bool = False,
        stroke: str = "dark",
        sw: float = 1,
        align: str = "center",
        valign: str = "middle",
        frame: str | None = None,
        opacity: int = 100,
        grow: str = "size",
        raw: bool = False,
    ) -> dict[str, Any]:
        name, eid = id, _id()
        is_lbl = name.startswith("lbl_")
        if not raw:
            k = self.sp if grow == "pos" else self.ss
            x, y, w, h = x * self.sp, y * self.sp, w * k, h * k
            size = round(size * self.fs)
        pad = (6 if is_lbl else 22) if shape == "rectangle" else 0
        inner_w = (w - 2 * pad) if shape == "rectangle" else w * (0.68 if shape == "ellipse" else 0.6)
        t = wrap(text, inner_w, size) if text else ""
        if t:
            tw, th = text_size(t, size)
            need = (
                th + (6 if is_lbl else 36)
                if shape == "rectangle"
                else (th / 0.68 + 16 if shape == "ellipse" else th * 1.9 + 30)
            )
            if h < need:
                self.grown.append((name, round(h), round(need)))
                h = need
        e = _base(
            shape,
            x,
            y,
            w,
            h,
            id=eid,
            backgroundColor=FILL.get(fill, fill),
            strokeColor=STROKE.get(stroke, stroke),
            strokeWidth=sw,
            strokeStyle="dashed" if dashed else "solid",
            frameId=self._fid(frame),
            opacity=opacity,
            roundness={"type": 3} if shape == "rectangle" else ({"type": 2} if shape != "line" else None),
        )
        self._add(e, name)
        if t:
            tx = x + (w - inner_w) / 2 if align != "center" else x + (w - tw) / 2
            ty = y + (h - th) / 2 if valign == "middle" else y + 18
            te = _base(
                "text",
                tx,
                ty,
                tw if align == "center" else inner_w,
                th,
                id=_id(),
                text=t,
                originalText=t,
                fontSize=size,
                fontFamily=FONT,
                textAlign=align,
                verticalAlign=valign,
                containerId=eid,
                lineHeight=LINE_H,
                autoResize=True,
                frameId=self._fid(frame),
            )
            e["boundElements"].append({"type": "text", "id": te["id"]})
            self.texts.append((te["id"], t))
            self._add(te)
        return e

    def html(
        self,
        id: str,
        x: float,
        y: float,
        w: float,
        h: float,
        source: str,
        values: dict[str, str] | None = None,
        frame: str | None = None,
    ) -> dict[str, Any]:
        """Show a screen or component from the project's ui folder as live HTML.

        `w` and `h` are CSS pixels and are not scaled, so a 390 wide phone screen is laid out as one.
        """
        return self.place_page(id, x * self.sp, y * self.sp, w, h, self.page(source, values), frame)

    def page(self, source: str, values: dict[str, str] | None = None) -> str:
        """Return the HTML page of a screen or component."""
        if self.ui_dir is None:
            raise DuskError(f"cannot show {source!r}: this Diagram was made without a ui_dir")
        return build_page(self.ui_dir, source, values)

    def place_page(
        self, id: str, x_px: float, y_px: float, w: float, h: float, page: str, frame: str | None = None
    ) -> dict[str, Any]:
        """Add a finished HTML page as a live element, with everything in pixels."""
        return self._add(
            _base(
                "iframe",
                x_px,
                y_px,
                w,
                h,
                strokeColor="#ced4da",
                backgroundColor=FILL["white"],
                frameId=self._fid(frame),
                # Excalidraw's own field for an element that holds HTML.
                customData={"generationData": {"status": "done", "html": page}},
            ),
            id,
        )

    def frame(self, id: str, x: float, y: float, w: float, h: float, name: str) -> dict[str, Any]:
        sp = self.sp
        return self._add(
            _base("frame", x * sp, y * sp, w * sp, h * sp, id=_id(), name=name, roundness=None),
            id,
        )

    # ---- arrows -----------------------------------------------------------
    @staticmethod
    def _anchor(e: dict[str, Any], side: str) -> tuple[float, float]:
        x, y, w, h = e["x"], e["y"], e["width"], e["height"]
        side, _, frac = side.partition(":")
        f = float(frac) if frac else 0.5
        return {
            "l": (x, y + h * f),
            "r": (x + w, y + h * f),
            "t": (x + w * f, y),
            "b": (x + w * f, y + h),
        }[side]

    def _auto_sides(self, a: dict[str, Any], b: dict[str, Any]) -> tuple[str, str]:
        ay = a["y"] + a["height"] / 2
        by = b["y"] + b["height"] / 2
        dy = by - ay
        if b["x"] >= a["x"] + a["width"] - 1:
            return "r", "l"
        if b["x"] + b["width"] <= a["x"] + 1:
            return "l", "r"
        return ("b", "t") if dy > 0 else ("t", "b")

    def arrow(
        self,
        src: str,
        dst: str,
        label: str | None = None,
        sides: str | None = None,
        via: list[tuple[float, float]] | None = None,
        dashed: bool = False,
        color: str = "dark",
        size: float = 14,
        label_at: float = 0.5,
        sw: float = 1,
        head: str | None = "arrow",
        tail: str | None = None,
        frame: str | None = None,
        label_dx: float = 0,
        label_dy: float = 0,
    ) -> dict[str, Any]:
        a, b = self.by_id[src], self.by_id[dst]
        s_side, d_side = (tuple(sides.split(",")) if sides else self._auto_sides(a, b))
        p0 = self._anchor(a, s_side)
        p1 = self._anchor(b, d_side)
        vs = [[vx * self.sp, vy * self.sp] for vx, vy in (via or [])]
        if vs:
            if s_side[0] in "tb":
                vs[0][0] = p0[0]
            else:
                vs[0][1] = p0[1]
            if d_side[0] in "tb":
                vs[-1][0] = p1[0]
            else:
                vs[-1][1] = p1[1]
        pts_abs = [p0] + [tuple(v) for v in vs] + [p1]
        x0, y0 = pts_abs[0]
        pts = [[px - x0, py - y0] for px, py in pts_abs]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ar = _base(
            "arrow",
            x0,
            y0,
            max(xs) - min(xs),
            max(ys) - min(ys),
            strokeColor=STROKE.get(color, color),
            strokeWidth=sw,
            strokeStyle="dashed" if dashed else "solid",
            roundness=None if via else {"type": 2},
            points=pts,
            lastCommittedPoint=None,
            startArrowhead=tail,
            endArrowhead=head,
            startBinding={"elementId": a["id"], "focus": 0, "gap": 4},
            endBinding={"elementId": b["id"], "focus": 0, "gap": 4},
            elbowed=False,
            frameId=self._fid(frame),
        )
        a["boundElements"].append({"type": "arrow", "id": ar["id"]})
        b["boundElements"].append({"type": "arrow", "id": ar["id"]})
        self._add(ar)
        if label:
            scaled_size = round(size * self.fs)
            seg = self._point_along(pts_abs, label_at)
            tw, th = text_size(label, scaled_size)
            bw, bh = tw + 12, th + 6
            self.box(
                "lbl_" + _id(),
                seg[0] - bw / 2 + label_dx * self.sp,
                seg[1] - bh / 2 + label_dy * self.sp,
                bw,
                bh,
                label,
                fill="white",
                stroke="transparent",
                size=scaled_size,
                frame=frame,
                raw=True,
            )
            lt = self.els[-1]
            lt["strokeColor"] = STROKE.get(color, "#495057") if color != "dark" else "#495057"
        return ar

    @staticmethod
    def _point_along(pts: list[tuple[float, float]], f: float) -> tuple[float, float]:
        segs = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        lens = [math.dist(p, q) for p, q in segs]
        tot = sum(lens) or 1.0
        target = tot * f
        for (p, q), seg_len in zip(segs, lens):
            if target <= seg_len:
                r = target / (seg_len or 1.0)
                return (p[0] + (q[0] - p[0]) * r, p[1] + (q[1] - p[1]) * r)
            target -= seg_len
        return pts[-1]

    # ---- output -----------------------------------------------------------
    def scene(self) -> dict[str, Any]:
        return {
            "type": "excalidraw",
            "version": 2,
            "source": "https://github.com/zsviczian/obsidian-excalidraw-plugin/releases/tag/2.25.3",
            "elements": [{**e, "index": _order_key(n)} for n, e in enumerate(self.els)],
            "appState": {
                "gridSize": 20,
                "gridStep": 5,
                "gridModeEnabled": False,
                "viewBackgroundColor": "#ffffff",
                "currentItemFontFamily": FONT,
                "currentItemRoughness": 0,
            },
            "files": {},
        }

    def render_md(self, tags: tuple[str, ...] = ("excalidraw",)) -> str:
        lines = [
            "---",
            "",
            "excalidraw-plugin: parsed",
            f"tags: [{', '.join(tags)}]",
            "",
            "---",
            "==⚠  Switch to EXCALIDRAW VIEW in the MORE OPTIONS menu of this document. ⚠== "
            "You can decompress Drawing data with the command palette: 'Decompress current Excalidraw file'. "
            "For more info check in plugin settings under 'Saving'",
            "",
            "",
            "# Excalidraw Data",
            "",
            "## Text Elements",
        ]
        for tid, t in self.texts:
            lines.append(f"{t} ^{tid}")
            lines.append("")
        lines += [
            "%%",
            "## Drawing",
            "```json",
            json.dumps(self.scene(), indent=1, ensure_ascii=False),
            "```",
            "%%",
            "",
        ]
        return "\n".join(lines)

    def write_md(self, path: str | Path, tags: tuple[str, ...] = ("excalidraw",)) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.render_md(tags=tags), encoding="utf-8")

    def write_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.scene(), indent=2), encoding="utf-8")
