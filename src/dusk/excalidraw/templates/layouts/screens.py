"""An app's screens side by side, shown live, and how a user moves between them."""

from __future__ import annotations

from typing import Any

from dusk.core.vault import VaultError
from dusk.excalidraw.chrome import Box, PageQuery, measure
from dusk.excalidraw.exlib import Diagram, _id, text_size
from dusk.excalidraw.templates.building_blocks import (
    LABEL_SIZE,
    draw_header,
    draw_legend_row,
    finalize_frame,
    label_px,
    wrap_label,
)
from dusk.excalidraw.templates.routing import Placement, Rect, bounds, draw_routes, place_and_route

DEVICES = {"phone": (390, 844), "tablet": (820, 1180), "browser": (1280, 800)}  # CSS pixels
# In pixels too. The edge is wide enough to keep a screen's square corners inside the rounded ones.
EDGE, BAR = 14.0, 44.0
NAME_SIZE, NAME_GAP = 16, 10.0
SHELL, SHELL_DETAIL = "#dee2e6", "#adb5bd"
BADGE = 24


class _Screen:
    def __init__(self, d: Diagram, spec: dict[str, Any], device: str, cell: tuple[int, int]) -> None:
        self.id = spec["id"]
        self.spec = spec
        self.device = spec.get("device", device)
        if self.device not in DEVICES:
            raise VaultError(f"ui_screens screen {self.id!r} has device {self.device!r}; use one of {list(DEVICES)}")
        self.cell = (int(spec.get("row", cell[0])), int(spec.get("col", cell[1])))
        width, height = DEVICES[self.device]
        self.w, self.h = float(spec.get("w", width)), float(spec.get("h", height))
        self.top = BAR if self.device == "browser" else EDGE
        self.outer = (self.w + 2 * EDGE, self.h + self.top + EDGE)
        self.page = d.page(spec.get("source", f"screens/{self.id}"), spec.get("values"))


def _read_screens(d: Diagram, specs: list[dict[str, Any]], device: str, cols: int) -> dict[str, _Screen]:
    if not specs:
        raise VaultError("ui_screens needs at least one screen")
    screens: dict[str, _Screen] = {}
    for n, spec in enumerate(specs):
        screen = _Screen(d, spec, device, divmod(n, max(1, cols)))
        if screen.id in screens:
            raise VaultError(f"ui_screens screen id {screen.id!r} is used twice")
        if any(screen.cell == other.cell for other in screens.values()):
            row, col = screen.cell
            raise VaultError(f"ui_screens has two screens at row {row}, col {col}; move {screen.id!r}")
        screens[screen.id] = screen
    return screens


def _find_starts(screens: dict[str, _Screen], flows: list[dict[str, Any]]) -> dict[tuple[str, str], Box]:
    """Return where each element is that a flow starts from, by screen and element id."""
    wanted: dict[str, list[str]] = {}
    for n, flow in enumerate(flows):
        for end in ("src", "dst"):
            if flow[end] not in screens:
                raise VaultError(f"ui_screens flow {n} has unknown {end} {flow[end]!r}; screens: {list(screens)}")
        if flow.get("from") and flow["from"] not in wanted.setdefault(flow["src"], []):
            wanted[flow["src"]].append(flow["from"])
    wanted = {screen: ids for screen, ids in wanted.items() if ids}
    if not wanted:
        return {}
    queries = tuple(PageQuery(screens[s].page, screens[s].w, screens[s].h, tuple(ids)) for s, ids in wanted.items())
    found: dict[tuple[str, str], Box] = {}
    for name, boxes in zip(wanted, measure(queries)):
        for element, box in boxes.items():
            if box is None:
                raise VaultError(f'ui_screens found no element with id="{element}" in screen {name!r}')
            x, y, w, h = box
            screen = screens[name]
            if w <= 0 or h <= 0 or not (0 <= x + w / 2 <= screen.w and 0 <= y + h / 2 <= screen.h):
                raise VaultError(
                    f"ui_screens cannot start an arrow at {element!r} in screen {name!r}: it is hidden, or outside "
                    f"the visible {screen.w:g} x {screen.h:g}"
                )
            found[name, element] = box
    return found


def _add_badges(screen: _Screen, starts: dict[tuple[str, str], Box], numbers: dict[tuple[str, str], int]) -> str:
    """Return the page with a number on each element that an arrow starts from.

    It has to be part of the page, because nothing in a drawing can be on top of a live element.
    """
    badges = ""
    for (name, element), (x, y, w, _) in starts.items():
        if name == screen.id:
            left = min(max(x + w - BADGE / 2, 2), screen.w - BADGE - 2)
            top = min(max(y - BADGE / 2, 2), screen.h - BADGE - 2)
            badges += (
                f'<div style="all:initial;position:absolute;left:{left:.0f}px;top:{top:.0f}px;width:{BADGE}px;'
                f"height:{BADGE}px;border-radius:50%;background:#1e1e1e;color:#fff;box-shadow:0 0 0 2px #fff;"
                f'font:700 13px/{BADGE}px Helvetica,Arial,sans-serif;text-align:center;pointer-events:none;'
                f'z-index:2147483647">{numbers[name, element]}</div>'
            )
    return screen.page.replace("</body></html>", f"{badges}</body></html>")


def _draw_screen(d: Diagram, screen: _Screen, area: Rect, page: str, name_px: int, frame_id: str) -> None:
    """Draw the device, its name above it, and the live page inside. They move as one."""
    first = len(d.els)
    x, y, w, h = area
    # No visible border: the layout check then compares the pages, not each page with its own device.
    parts: dict[str, Any] = {"stroke": "transparent", "frame": frame_id, "raw": True}
    d.box(screen.id, x, y, w, h, fill=SHELL, **parts)
    if screen.device == "browser":
        for n in range(3):
            d.box(f"{screen.id}_dot{n}", x + 22 + n * 20, y + 16, 12, 12, fill=SHELL_DETAIL, shape="ellipse", **parts)
        d.box(f"{screen.id}_bar", x + 96, y + 9, w - 96 - EDGE, 26, fill="white", **parts)
        if screen.spec.get("url"):
            d.text(x + 110, y + 13, screen.spec["url"], size=14, color="grey", frame=frame_id, raw=True)
    d.place_page(f"{screen.id}_page", x + EDGE, y + screen.top, screen.w, screen.h, page, frame_id)
    name = screen.spec.get("label", screen.id)
    d.text(x, y - NAME_GAP - text_size(name, name_px)[1], name, size=name_px, frame=frame_id, raw=True)
    group = _id()
    for element in d.els[first:]:
        element["groupIds"] = [group]


def ui_screens(
    d: Diagram,
    ox: float,
    oy: float,
    *,
    frame_id: str = "F_screens",
    frame_name: str = "Screens",
    title: str,
    subtitle: str = "",
    screens: list[dict[str, Any]],
    flows: list[dict[str, Any]] | None = None,
    legend_items: list[tuple[str, str, str, bool]] | None = None,
    mod: Any | None = None,
    device: str = "browser",
    cols: int = 4,
    col_gap: float = 170,
    row_gap: float = 150,
) -> tuple[float, float]:
    """Show an app's screens in their devices, with arrows for how a user moves between them.

    A flow with `from` starts level with that element. The element gets a number, and so does the
    arrow, because arrows cannot be drawn on top of a live screen. Gaps widen when arrows need room.
    """
    flows = flows or []
    shown = _read_screens(d, screens, device, cols)
    starts = _find_starts(shown, flows)
    numbers = {start: n for n, start in enumerate(starts, 1)}
    font_px, name_px = round(LABEL_SIZE * d.fs), round(NAME_SIZE * d.fs)
    margin_x = 48.0

    def name_of(screen: _Screen) -> str:
        return screen.spec.get("label", screen.id)

    rows = sorted({s.cell[0] for s in shown.values()})
    columns = sorted({s.cell[1] for s in shown.values()})
    col_w = {
        c: max(max(s.outer[0], text_size(name_of(s), name_px)[0]) for s in shown.values() if s.cell[1] == c)
        for c in columns
    }
    row_h = {r: max(s.outer[1] for s in shown.values() if s.cell[0] == r) for r in rows}
    name_h = max(text_size(name_of(s), name_px)[1] for s in shown.values()) + NAME_GAP

    def arrange(grow: float) -> Placement:
        place = Placement({}, touch_cost=400.0)
        for s in shown.values():
            row, col = rows.index(s.cell[0]), columns.index(s.cell[1])
            x = sum(col_w[c] for c in columns[:col]) + col * col_gap * d.sp * grow
            y = sum(row_h[r] + name_h for r in rows[:row]) + row * row_gap * d.sp * grow
            place.boxes[s.id] = Rect(x, y, *s.outer)
            tw, th = text_size(name_of(s), name_px)
            place.keep_clear.append(Rect(x, y - NAME_GAP - th, tw, th))
        for n, flow in enumerate(flows):
            if flow.get("from"):
                x, y, w, h = starts[flow["src"], flow["from"]]
                outer = place.boxes[flow["src"]]
                place.starts[n] = (outer.x + EDGE + x + w / 2, outer.y + shown[flow["src"]].top + y + h / 2)
        return place

    labels = []
    for flow in flows:
        text = flow.get("label", "")
        if flow.get("from"):
            text = f"{numbers[flow['src'], flow['from']]} · {text}" if text else str(numbers[flow["src"], flow["from"]])
        labels.append(wrap_label(text, col_gap * d.sp - 50, font_px))
    place, routes, _ = place_and_route(arrange, flows, [label_px(text, font_px) if text else None for text in labels])

    area = bounds(place, routes)
    total_w = max(margin_x * 2 + area.w / d.sp, 900.0)
    frame_el = d.frame(frame_id, ox, oy, total_w, 400, frame_name)
    top = draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 20
    dx, dy = (ox + margin_x) * d.sp - area.x, top * d.sp - area.y

    for s in shown.values():
        x, y, w, h = place.boxes[s.id]
        _draw_screen(d, s, Rect(x + dx, y + dy, w, h), _add_badges(s, starts, numbers), name_px, frame_id)
    draw_routes(d, flows, routes, labels, dx, dy, font_px, frame_id)

    cur_y = top + area.h / d.sp + 40
    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)
