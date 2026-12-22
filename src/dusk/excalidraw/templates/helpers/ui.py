"""Generic UI mock-up helpers for Excalidraw frames: app shells (browser, sidebar nav,
Slack, WhatsApp phone), chat bubbles, buttons, pills, tables, checks, and code cards.

Every shape is either fill-only (stroke transparent) or outline-only (fill transparent) so
nested UI panels never trip the overlap validator.
"""

from __future__ import annotations

from typing import Any

from dusk.excalidraw.exlib import Diagram, _base, _id, line_w, text_size


def wrap(text: str, width_px: float, size: float) -> str:
    """Wrap text flush-left (no hanging indent) for UI copy."""
    out: list[str] = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            cand = (cur + " " + word) if cur else word
            if line_w(cand, size) <= width_px or not cur:
                cur = cand
            else:
                out.append(cur)
                cur = word
        out.append(cur)
    return "\n".join(out)


SP = 1.3  # matches checker.py default position scale

C = {
    "ink": "#1f2937",
    "sub": "#6b7280",
    "faint": "#9ca3af",
    "line": "#e5e7eb",
    "bg": "#f8fafc",
    "white": "#ffffff",
    "brand": "#4f46e5",
    "brand_soft": "#eef2ff",
    "ok": "#15803d",
    "ok_soft": "#dcfce7",
    "warn": "#b45309",
    "warn_soft": "#fef3c7",
    "bad": "#b91c1c",
    "bad_soft": "#fee2e2",
    "info": "#0369a1",
    "info_soft": "#e0f2fe",
    "violet_soft": "#f3e8ff",
    "violet": "#7e22ce",
    "chrome": "#e5e7eb",
    "nav": "#111827",
    "slack_side": "#3f0e40",
    "slack_hl": "#1164a3",
    "slack_btn": "#007a5a",
    "slack_bar": "#e8912d",
    "wa_head": "#075e54",
    "wa_bg": "#efeae2",
    "wa_out": "#d9fdd3",
    "wa_in": "#ffffff",
    "wa_btn": "#027eb5",
    "code_bg": "#0f172a",
    "code_fg": "#e2e8f0",
    "code_key": "#93c5fd",
    "code_dim": "#94a3b8",
    "code_str": "#fde68a",
}
LH = 1.25
CORNER = 40.0  # a little more than the corner radius of a large rounded box


class UI:
    """Draws UI mock-up primitives in raw scaled pixels inside one Excalidraw frame."""

    def __init__(self, d: Diagram, frame_id: str, prefix: str) -> None:
        self.d = d
        self.F = frame_id
        self.p = prefix
        self.n = 0
        self.stretch: list[dict[str, Any]] = []

    def finish(self, bottom: float) -> float:
        for e in self.stretch:
            e["height"] = bottom - e["y"]
        self.stretch = []
        return bottom

    def _nm(self, name: str | None = None) -> str:
        self.n += 1
        return name or f"{self.p}_{self.n}"

    # ---- primitives ------------------------------------------------------
    def fill(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        color: str,
        round: bool = True,
        ellipse: bool = False,
        name: str | None = None,
        opacity: int = 100,
    ) -> dict[str, Any]:
        e = self.d.box(
            self._nm(name),
            x,
            y,
            w,
            h,
            fill=color,
            stroke="transparent",
            shape="ellipse" if ellipse else "rectangle",
            raw=True,
            frame=self.F,
            opacity=opacity,
        )
        if not round:
            e["roundness"] = None
        return e

    def outline(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        color: str | None = None,
        sw: float = 1,
        round: bool = True,
        dashed: bool = False,
        name: str | None = None,
        ellipse: bool = False,
    ) -> dict[str, Any]:
        e = self.d.box(
            self._nm(name),
            x,
            y,
            w,
            h,
            fill="none",
            stroke=color or C["line"],
            sw=sw,
            dashed=dashed,
            shape="ellipse" if ellipse else "rectangle",
            raw=True,
            frame=self.F,
        )
        if not round:
            e["roundness"] = None
        return e

    def panel(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: str | None = None,
        border: str | None = None,
        sw: float = 1,
        round: bool = True,
        name: str | None = None,
        dashed: bool = False,
    ) -> dict[str, Any]:
        self.fill(x, y, w, h, fill or C["white"], round=round)
        return self.outline(x, y, w, h, border or C["line"], sw=sw, round=round, name=name, dashed=dashed)

    def text(
        self,
        x: float,
        y: float,
        s: str,
        size: float = 20,
        color: str | None = None,
        w: float | None = None,
        mono: bool = False,
        align: str = "left",
    ) -> dict[str, Any]:
        if w is not None:
            s = wrap(s, w, size)
        e = self.d.text(x, y, s, size=size, color=color or C["ink"], align=align, raw=True, frame=self.F)
        if mono:
            e["fontFamily"] = 3
            lines = e["text"].split("\n")
            e["width"] = max(len(line) for line in lines) * size * 0.6
        return e

    def ctext(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        s: str,
        size: float = 20,
        color: str | None = None,
    ) -> dict[str, Any]:
        tw, th = text_size(s, size)
        return self.text(x + (w - tw) / 2, y + (h - th) / 2, s, size=size, color=color)

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        color: str | None = None,
        sw: float = 1,
        dashed: bool = False,
    ) -> dict[str, Any]:
        e = _base(
            "line",
            x1,
            y1,
            abs(x2 - x1),
            abs(y2 - y1),
            id=_id(),
            strokeColor=color or C["line"],
            strokeWidth=sw,
            strokeStyle="dashed" if dashed else "solid",
            points=[[0, 0], [x2 - x1, y2 - y1]],
            lastCommittedPoint=None,
            startArrowhead=None,
            endArrowhead=None,
            startBinding=None,
            endBinding=None,
            frameId=self.d._fid(self.F),
        )
        return self.d._add(e)

    # ---- widgets ---------------------------------------------------------
    def button(
        self,
        x: float,
        y: float,
        label: str,
        kind: str = "primary",
        size: float = 20,
        h: float | None = None,
        w: float | None = None,
    ) -> float:
        tw = line_w(label, size)
        h = h or size * 2.1
        w = w or tw + size * 1.6
        if kind == "primary":
            self.fill(x, y, w, h, C["brand"])
            col = C["white"]
        elif kind == "slack":
            self.fill(x, y, w, h, C["slack_btn"])
            col = C["white"]
        elif kind in ("secondary", "slack_secondary"):
            self.panel(x, y, w, h, C["white"], "#d1d5db")
            col = C["ink"]
        elif kind in ("danger", "slack_danger"):
            self.panel(x, y, w, h, C["white"], "#d1d5db")
            col = C["bad"]
        elif kind == "wa":
            self.fill(x, y, w, h, C["wa_in"])
            col = C["wa_btn"]
        else:
            col = C["brand"]
        self.ctext(x, y, w, h, label, size=size, color=col)
        return w

    def buttons(
        self, x: float, y: float, specs: list[tuple[str, str]], size: float = 20, gap: float = 14
    ) -> float:
        h = size * 2.1
        for label, kind in specs:
            x += self.button(x, y, label, kind, size=size, h=h) + gap
        return y + h

    def pill(self, x: float, y: float, label: str, fg: str, bg: str, size: float = 16) -> float:
        w, h = line_w(label, size) + size * 1.2, size * 1.7
        self.fill(x, y, w, h, bg)
        self.ctext(x, y, w, h, label, size=size, color=fg)
        return w

    def avatar(
        self,
        x: float,
        y: float,
        dia: float,
        initials: str,
        bg: str,
        fg: str | None = None,
        square: bool = False,
        size: float | None = None,
    ) -> None:
        self.fill(x, y, dia, dia, bg, ellipse=not square)
        self.ctext(x, y, dia, dia, initials, size=size or round(dia * 0.42), color=fg or C["white"])

    def bubble(
        self,
        x: float,
        y: float,
        w: float,
        s: str,
        fill: str,
        size: float = 20,
        pad: float = 18,
        color: str | None = None,
        right: bool = False,
        meta: str | None = None,
        shrink: bool = True,
    ) -> tuple[float, dict[str, Any]]:
        t = wrap(s, w - 2 * pad, size)
        tw, th = text_size(t, size)
        bw = min(w, tw + 2 * pad + 4) if shrink else w
        mh = size * 0.8 * LH if meta else 0
        bh = th + 2 * pad + mh
        bx = x + w - bw if right else x
        e = self.fill(bx, y, bw, bh, fill)
        self.text(bx + pad, y + pad, t, size=size, color=color)
        if meta:
            ms = round(size * 0.7)
            self.text(
                bx + bw - pad - line_w(meta, ms),
                y + bh - pad * 0.6 - ms * LH,
                meta,
                size=ms,
                color=C["sub"],
            )
        return y + bh, e

    def table(
        self,
        x: float,
        y: float,
        widths: list[float],
        header: list[str],
        rows: list[list[Any]],
        size: float = 19,
        row_h: float | None = None,
        aligns: list[str] | None = None,
        head_bg: str | None = None,
        zebra: bool = False,
        colors: dict[tuple[int, int], str] | None = None,
    ) -> float:
        aligns = aligns or ["l"] * len(widths)
        colors = colors or {}
        row_h = row_h or size * 2.0
        tot = sum(widths)
        pad = 12

        def cells(vals: list[Any], yy: float, sz: float, hdr: bool, ri: int | None = None) -> float:
            cx = x
            lines_max = 1
            for v, cw in zip(vals, widths):
                t = wrap(str(v), cw - 2 * pad, sz)
                lines_max = max(lines_max, t.count("\n") + 1)
            h = max(row_h, lines_max * sz * LH + sz)
            if hdr and head_bg:
                self.fill(x, yy, tot, h, head_bg, round=False)
            elif zebra and ri is not None and ri % 2 == 1:
                self.fill(x, yy, tot, h, C["bg"], round=False)
            for ci, (v, cw) in enumerate(zip(vals, widths)):
                t = wrap(str(v), cw - 2 * pad, sz)
                tw, th = text_size(t, sz)
                tx = cx + cw - pad - tw if aligns[ci] == "r" else cx + pad
                col = C["sub"] if hdr else colors.get((ri, ci), C["ink"])
                self.text(tx, yy + (h - th) / 2, t, size=sz, color=col)
                cx += cw
            self.line(x, yy + h, x + tot, yy + h, C["line"])
            return yy + h

        y = cells(header, y, size - 2, True)
        for ri, row in enumerate(rows):
            y = cells(row, y, size, False, ri)
        return y

    def checks(
        self,
        x: float,
        y: float,
        w: float,
        items: list[tuple[str, str]],
        size: float = 19,
        pad: float = 16,
    ) -> float:
        icon = {
            "ok": ("✓", C["ok"]),
            "warn": ("!", C["warn"]),
            "info": ("i", C["info"]),
            "bad": ("✕", C["bad"]),
        }
        lines = [(k, wrap(t, w - 2 * pad - size * 1.6, size)) for k, t in items]
        h = sum(text_size(t, size)[1] + 8 for _, t in lines) + 2 * pad - 8
        self.fill(x, y, w, h, C["bg"])
        yy = y + pad
        for k, t in lines:
            ch, col = icon[k]
            self.text(x + pad, yy, ch, size=size, color=col)
            self.text(x + pad + size * 1.4, yy, t, size=size, color=C["ink"])
            yy += text_size(t, size)[1] + 8
        return y + h

    def code(
        self,
        x: float,
        y: float,
        w: float,
        lines: list[Any],
        size: float = 19,
        pad: float = 22,
        title: str | None = None,
        badge: tuple[str, str, str] | None = None,
        name: str | None = None,
    ) -> tuple[float, dict[str, Any]]:
        lh = size * LH
        top = size * 2.2 if title else 0
        h = top + pad * 2 + len(lines) * lh
        self.fill(x, y, w, h, C["code_bg"])
        e = self.outline(x, y, w, h, C["code_bg"], name=name)
        if title:
            self.fill(x, y, w, top, "#1e293b")
            self.text(x + pad, y + (top - size * LH) / 2, title, size=size, color=C["code_dim"], mono=True)
            if badge:
                label, fg, bg = badge
                bw = line_w(label, size - 3) + (size - 3) * 1.2
                self.pill(x + w - pad - bw, y + (top - (size - 3) * 1.7) / 2, label, fg, bg, size=size - 3)
        yy = y + top + pad
        for ln in lines:
            s, k = (ln, "fg") if isinstance(ln, str) else ln
            if s:
                self.text(x + pad, yy, s, size=size, color=C[f"code_{k}"], mono=True)
            yy += lh
        return y + h, e

    # ---- shells ----------------------------------------------------------
    # A shape is either fully round or fully square. Square patches cover the round corners that
    # end up inside the window, so that only its outer corners stay round.
    def _window(self, x: float, y: float, w: float, h: float, bar_h: float, bar: str) -> None:
        """Fill a rounded window with a title bar on top and white below."""
        self.stretch.append(self.fill(x, y, w, h, bar))
        self.stretch.append(self.fill(x, y + bar_h, w, h - bar_h, C["white"]))
        self.fill(x, y + bar_h, w, CORNER, C["white"], round=False)

    def _sidebar(self, x: float, y: float, w: float, h: float, color: str) -> None:
        """Fill a column at the left edge of a window, below its title bar."""
        self.stretch.append(self.fill(x, y, w, h, color))
        self.stretch.append(self.fill(x + CORNER, y, w - CORNER, h, color, round=False))
        self.fill(x, y, CORNER, CORNER, color, round=False)

    def browser(
        self, x: float, y: float, w: float, h: float, url: str, name: str | None = None
    ) -> float:
        self._window(x, y, w, h, 56, C["chrome"])
        for i, col in enumerate(("#ff5f57", "#febc2e", "#28c840")):
            self.fill(x + 22 + i * 26, y + 20, 16, 16, col, ellipse=True)
        self.fill(x + 120, y + 12, w - 240, 32, C["white"])
        self.text(x + 140, y + 17, url, size=17, color=C["sub"])
        self.stretch.append(self.outline(x, y, w, h, "#9ca3af", sw=2, name=name))
        return y + 56

    def app_nav(
        self,
        x: float,
        y: float,
        h: float,
        brand: str = "App",
        items: list[str] | None = None,
        active: str | None = None,
        w: float = 230,
    ) -> float:
        self._sidebar(x, y, w, h, C["nav"])
        self.text(x + 26, y + 26, brand, size=26, color=C["white"])
        nav_items = items or ["Home", "Projects", "Tasks", "Docs", "Settings"]
        active_item = active if active is not None else nav_items[0]
        for i, it in enumerate(nav_items):
            iy = y + 96 + i * 52
            if it == active_item:
                self.fill(x + 12, iy - 6, w - 24, 40, "#374151")
            self.text(x + 30, iy, it, size=19, color=C["white"] if it == active_item else "#9ca3af")
        return x + w

    def slack_shell(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        channel: str,
        workspace: str = "Workspace",
        app_name: str = "Bot",
        name: str | None = None,
        side_w: float = 240,
        items: list[str] | None = None,
    ) -> tuple[float, float]:
        self._window(x, y, w, h, 46, "#350d36")
        self.fill(x + w / 2 - 230, y + 9, 460, 28, "#5d3a5e")
        self.text(x + w / 2 - 210, y + 13, f"Search {workspace}", size=16, color="#d1c4d1")
        self._sidebar(x, y + 46, side_w, h - 46, C["slack_side"])
        self.text(x + 22, y + 66, workspace, size=22, color=C["white"])
        channels = items or ["# general", "# engineering", "# ops"]
        yy = y + 120
        self.text(x + 22, yy, "Channels", size=16, color="#bcabbc")
        yy += 34
        for it in channels:
            self.text(x + 30, yy, it, size=17, color="#d1c4d1")
            yy += 34
        yy += 16
        self.text(x + 22, yy, "Apps", size=16, color="#bcabbc")
        yy += 30
        self.fill(x + 10, yy - 4, side_w - 20, 32, C["slack_hl"])
        self.text(x + 30, yy, app_name, size=17, color=C["white"])
        cx = x + side_w
        self.text(cx + 24, y + 64, channel, size=22, color=C["ink"])
        self.line(cx, y + 106, x + w, y + 106, C["line"])
        self.stretch.append(self.outline(x, y, w, h, "#9ca3af", sw=2, name=name))
        return cx, y + 106

    def slack_msg_head(
        self,
        x: float,
        y: float,
        who: str = "Bot",
        time: str = "10:41",
        app: bool = True,
        initials: str = "B",
        bg: str | None = None,
    ) -> tuple[float, float]:
        self.avatar(x, y, 52, initials, bg or C["brand"], square=True, size=22)
        tx = x + 70
        self.text(tx, y, who, size=20, color=C["ink"])
        nx = tx + line_w(who, 20) + 10
        if app:
            nx += self.pill(nx, y + 2, "APP", C["sub"], C["line"], size=12) + 10
        self.text(nx, y + 3, time, size=16, color=C["sub"])
        return tx, y + 34

    def phone(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        sub: str = "business account",
        initials: str = "A",
        name: str | None = None,
    ) -> tuple[float, float, float, float]:
        bez = 18
        self.fill(x, y, w, h, "#111827")
        sx, sy, sw_, sh = x + bez, y + bez, w - 2 * bez, h - 2 * bez
        self.fill(sx, sy, sw_, sh, C["wa_bg"])
        self.fill(sx, sy, sw_, 120, C["wa_head"], round=False)
        self.fill(x + w / 2 - 70, y + bez + 6, 140, 24, "#111827")
        self.text(sx + 20, sy + 62, "‹", size=30, color=C["white"])
        self.avatar(sx + 50, sy + 56, 46, initials, C["brand"], size=20)
        self.text(sx + 110, sy + 56, title, size=22, color=C["white"])
        self.text(sx + 110, sy + 86, sub, size=15, color="#cfe9e4")
        self.fill(sx + 14, sy + sh - 74, sw_ - 100, 56, C["white"])
        self.text(sx + 36, sy + sh - 58, "Message", size=19, color=C["faint"])
        self.fill(sx + sw_ - 72, sy + sh - 74, 56, 56, "#00a884", ellipse=True)
        self.outline(x, y, w, h, "#111827", sw=3, name=name)
        return sx, sy + 120, sw_, sy + sh - 90

    def chat_input(self, x: float, y: float, w: float, hint: str = "Ask anything…") -> float:
        self.panel(x, y, w, 64, C["white"], "#d1d5db")
        self.text(x + 22, y + 20, hint, size=19, color=C["faint"])
        self.fill(x + w - 54, y + 12, 40, 40, C["brand"])
        self.ctext(x + w - 54, y + 12, 40, 40, "↑", size=20, color=C["white"])
        return y + 64

    def agent_line(
        self, x: float, y: float, w: float, s: str, initials: str = "A", size: float = 20
    ) -> float:
        self.avatar(x, y, 40, initials, C["brand"], size=18)
        t = self.text(x + 56, y + 6, s, size=size, w=w - 56)
        return y + 6 + t["height"]


def start_frame(
    d: Diagram, mod: Any, ox: float, oy: float, frame_id: str, frame_name: str, heading: str, intro: str
) -> tuple[dict[str, Any], float, float, float, float, float]:
    w = mod.W
    fr = d.frame(frame_id, ox, oy, w, 100, frame_name)
    x0, y0 = ox * SP, oy * SP
    x, cw = x0 + 52, w * SP - 52 - 60
    d.text(x, y0 + 39, heading, size=46, raw=True, frame=frame_id)
    t = d.text(x, y0 + 110, intro, size=24, color="grey", w=cw - 100, raw=True, frame=frame_id)
    return fr, x, t["y"] + t["height"] + 60, cw, x0, y0


def end_frame(fr: dict[str, Any], mod: Any, y0: float, y_end: float) -> None:
    fr["height"] = y_end + 70 - y0
    mod.H = fr["height"] / SP


def section(d: Diagram, frame_id: str, x: float, y: float, s: str, size: float = 28) -> float:
    d.text(x, y, s, size=size, color="grey", raw=True, frame=frame_id)
    return y + size * LH + 22
