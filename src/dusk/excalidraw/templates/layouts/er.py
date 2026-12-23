"""Database tables or entities, and how they relate."""

from __future__ import annotations

from typing import Any

from dusk.common.errors import DuskError
from dusk.excalidraw.exlib import LINE_H, Diagram, text_size, wrap
from dusk.excalidraw.templates.building_blocks import (
    LABEL_SIZE,
    draw_header,
    draw_legend_row,
    draw_line,
    finalize_frame,
    label_px,
    wrap_label,
)
from dusk.excalidraw.templates.routing import (
    Placement,
    Point,
    Rect,
    bounds,
    draw_routes,
    place_and_route,
)

# What stands at the src and at the dst end.
RELATION_TYPES = {
    "one-to-one": ("one", "one"),
    "one-to-many": ("one", "many"),
    "many-to-one": ("many", "one"),
    "many-to-many": ("many", "many"),
}
# In pixels
PAD_X, PAD_TOP, PAD_BOTTOM = 22.0, 18.0, 22.0
COLUMN_GAP = 18.0
FOOT, FOOT_HALF = 16.0, 7.0  # length and half the width of the symbols at the ends of a relation


class _Table:
    """One table: its text in columns, and the height of the middle of each field."""

    def __init__(self, d: Diagram, spec: dict[str, Any], cell: tuple[int, int], width: float) -> None:
        self.id = spec["id"]
        self.spec = spec
        self.row, self.col = int(spec.get("row", cell[0])), int(spec.get("col", cell[1]))
        self.font_px = round(spec.get("size", 13) * d.fs)
        self.w = width * d.ss
        line_h = self.font_px * LINE_H
        inner = self.w - 2 * PAD_X
        fields = [self._read(f) for f in spec.get("fields", [])]
        keys, types = [key for _, key, _ in fields], [kind for _, _, kind in fields]

        self.title = wrap(spec.get("name", self.id).upper(), inner, self.font_px)
        title_lines = self.title.count("\n") + 1
        self.divider_y = PAD_TOP + (title_lines + 0.5) * line_h if fields else None
        self.fields_y = PAD_TOP + (title_lines + 1) * line_h

        key_w = max((text_size(k, self.font_px)[0] + COLUMN_GAP for k in keys if k), default=0.0)
        type_w = min(max((text_size(t, self.font_px)[0] for t in types if t), default=0.0), inner * 0.45)
        name_w = inner - key_w - (type_w + COLUMN_GAP if type_w else 0.0)
        columns: tuple[list[str], list[str], list[str]] = ([], [], [])
        self.middle: dict[str, float] = {}
        for text, key, kind in fields:
            middle = self.fields_y + (len(columns[0]) + 0.5) * line_h
            for name in self._names(text):
                self.middle.setdefault(name, middle)
            cells = [[key], wrap(text, name_w, self.font_px).split("\n"), wrap(kind, max(type_w, 1.0), self.font_px).split("\n")]
            height = max(len(c) for c in cells)
            for column, lines in zip(columns, cells):
                column += lines + [""] * (height - len(lines))
        self.h = max(110 * d.ss, self.fields_y + len(columns[0]) * line_h + PAD_BOTTOM)

        type_x = PAD_X + key_w + text_size("\n".join(columns[1]) or " ", self.font_px)[0] + COLUMN_GAP
        self.columns = [
            (x, "\n".join(lines), color)
            for x, lines, color in (
                (PAD_X, columns[0], "#495057"),
                (PAD_X + key_w, columns[1], "dark"),
                (type_x, columns[2], "#495057"),
            )
            if any(lines)
        ]

    def _read(self, field: str | dict[str, Any]) -> tuple[str, str, str]:
        if isinstance(field, str):
            return field, "", ""
        unknown = sorted(set(field) - {"name", "type", "key"})
        if unknown or not field.get("name"):
            problem = f"unknown {unknown}" if unknown else "no name"
            raise DuskError(f"er_schema table {self.id!r} has a field with {problem}; use name, type and key: {field}")
        return str(field["name"]), str(field.get("key", "")), str(field.get("type", ""))

    @staticmethod
    def _names(text: str) -> list[str]:
        """Return what a relation can call this field: 'id (PK)' and 'PK id: int' are id, and 'a, b' is a or b."""
        parts = [[word for word in part.split() if word not in ("PK", "FK")] for part in text.split(",")]
        return [words[0].rstrip(":") for words in parts if words]


def _read_tables(d: Diagram, specs: list[dict[str, Any]], cols: int, width: float) -> dict[str, _Table]:
    if not specs:
        raise DuskError("er_schema needs at least one table")
    tables: dict[str, _Table] = {}
    for n, spec in enumerate(specs):
        table = _Table(d, spec, divmod(n, max(1, cols)), width)
        if table.id in tables:
            raise DuskError(f"er_schema table id {table.id!r} is used twice")
        if any((table.row, table.col) == (other.row, other.col) for other in tables.values()):
            raise DuskError(f"er_schema has two tables at row {table.row}, col {table.col}; move {table.id!r}")
        tables[table.id] = table
    return tables


def _find_end(tables: dict[str, _Table], ref: str, where: str) -> tuple[str, str | None]:
    """Split 'table.field' or 'table'. A table id may contain dots itself, such as 'public.users'."""
    if ref in tables:
        return ref, None
    table, _, field = ref.rpartition(".")
    if table not in tables:
        raise DuskError(f"{where} {ref!r} is not a table; tables: {list(tables)}")
    if field not in tables[table].middle:
        raise DuskError(f"{where} {ref!r}: {table} has no field {field!r}; fields: {list(tables[table].middle)}")
    return table, field


def _draw_table(d: Diagram, table: _Table, x: float, y: float, frame_id: str) -> str:
    """Draw a table at a position in pixels, and return the group that makes it move as one."""
    first = len(d.els)
    spec = table.spec
    stroke = spec.get("stroke", "dark")
    card = d.box(
        table.id,
        x,
        y,
        table.w,
        table.h,
        fill=spec.get("fill", "grey"),
        stroke=stroke,
        dashed=bool(spec.get("dashed", False)),
        sw=spec.get("sw", 1.5),
        frame=frame_id,
        raw=True,
    )
    d.text(x + PAD_X, y + PAD_TOP, table.title, size=table.font_px, frame=frame_id, raw=True)
    if table.divider_y is not None:
        line_y = (y + table.divider_y) / d.sp
        draw_line(d, x / d.sp, line_y, (x + table.w) / d.sp, line_y, frame_id, color=stroke)
    for column_x, text, color in table.columns:
        d.text(x + column_x, y + table.fields_y, text, size=table.font_px, color=color, frame=frame_id, raw=True)
    group = f"{card['id']}-card"
    for element in d.els[first:]:
        element["groupIds"] = [group]
    return group


def _draw_symbol(d: Diagram, kind: str, end: Point, before: Point, color: str, frame_id: str, group: str) -> None:
    """Draw 'one' as a bar and 'many' as a crow's foot, where a relation meets a table.

    They are lines of their own, because not every Excalidraw version has them as arrowheads.
    """
    away_x = (before[0] > end[0]) - (before[0] < end[0])
    away_y = (before[1] > end[1]) - (before[1] < end[1])

    def spot(along: float, across: float) -> Point:
        return (
            (end[0] + away_x * along + away_y * across) / d.sp,
            (end[1] + away_y * along + away_x * across) / d.sp,
        )

    if kind == "one":
        strokes = [(spot(FOOT * 0.7, -FOOT_HALF), spot(FOOT * 0.7, FOOT_HALF))]
    else:
        strokes = [(spot(FOOT, 0), spot(0, side)) for side in (-FOOT_HALF, FOOT_HALF)]
    for a, b in strokes:
        draw_line(d, *a, *b, frame_id, color=color, sw=1.5)["groupIds"] = [group]


def er_schema(
    d: Diagram,
    ox: float,
    oy: float,
    *,
    frame_id: str = "F_er",
    frame_name: str = "Data Model",
    title: str,
    subtitle: str = "",
    tables: list[dict[str, Any]],
    relations: list[dict[str, Any]] | None = None,
    legend_items: list[tuple[str, str, str, bool]] | None = None,
    mod: Any | None = None,
    cols: int = 3,
    table_width: float = 460,
    col_gap: float = 130,
    row_gap: float = 74,
) -> tuple[float, float]:
    """Build a database diagram: tables with their fields, and relations that go around the tables.

    A relation joins two tables, or two fields as in "orders.user_id". Relations that meet at the
    same field join into one line there. Gaps widen when the relations need room.
    """
    relations = relations or []
    shown = _read_tables(d, tables, cols, table_width)
    ends: list[tuple[tuple[str, str | None], tuple[str, str | None]]] = []
    for n, relation in enumerate(relations):
        where = f"er_schema relation {n}:"
        ends.append((_find_end(shown, relation["src"], f"{where} src"), _find_end(shown, relation["dst"], f"{where} dst")))
        if relation.get("type") and relation["type"] not in RELATION_TYPES:
            raise DuskError(f"{where} unknown type {relation['type']!r}; use one of {list(RELATION_TYPES)}")
    edges = [{**r, "src": src, "dst": dst} for r, ((src, _), (dst, _)) in zip(relations, ends)]

    margin_x = 48.0
    font_px = round(LABEL_SIZE * d.fs)
    row_h: dict[int, float] = {}
    for t in shown.values():
        row_h[t.row] = max(row_h.get(t.row, 0.0), t.h)

    def arrange(grow: float) -> Placement:
        row_y, y = {}, 0.0
        for row in range(max(row_h) + 1):
            row_y[row] = y
            y += row_h.get(row, 110 * d.ss) + row_gap * d.sp * grow
        place = Placement({}, touch_cost=1200.0, level_gap=0.0)
        for t in shown.values():
            place.boxes[t.id] = Rect(t.col * (table_width + col_gap * grow) * d.sp, row_y[t.row], t.w, t.h)
        for n, pair in enumerate(ends):
            for (table, field), spots in zip(pair, (place.starts, place.ends)):
                if field is not None:
                    box = place.boxes[table]
                    spots[n] = (box.x + box.w / 2, box.y + shown[table].middle[field])
            place.joins[n] = frozenset(f"{table}.{field}" for table, field in pair if field is not None)
        return place

    between = (table_width * (d.sp - d.ss)) + col_gap * d.sp
    labels = [wrap_label(r.get("label", ""), between - 50, font_px) for r in relations]
    place, routes, _ = place_and_route(arrange, edges, [label_px(text, font_px) if text else None for text in labels])

    area = bounds(place, routes)
    n_cols = max(t.col for t in shown.values()) + 1
    least_w = margin_x * 2 + n_cols * table_width + (n_cols - 1) * col_gap
    total_w = max(margin_x * 2 + area.w / d.sp, least_w)
    frame_el = d.frame(frame_id, ox, oy, total_w, 400, frame_name)
    top = draw_header(d, ox, oy, frame_id, title, subtitle, total_w - margin_x * 2) + 22
    dx, dy = (ox + margin_x) * d.sp - area.x, top * d.sp - area.y

    groups = {}
    for t in shown.values():
        box = place.boxes[t.id]
        groups[t.id] = _draw_table(d, t, box.x + dx, box.y + dy, frame_id)

    first = len(d.els)
    draw_routes(d, edges, routes, labels, dx, dy, font_px, frame_id)
    arrows = [e for e in d.els[first:] if e["type"] == "arrow"]
    drawn = set()
    for edge, route, arrow in zip(edges, routes, arrows):
        if not edge.get("type"):
            continue
        arrow["endArrowhead"] = None
        points = [(x + dx, y + dy) for x, y in route.points]
        kinds = RELATION_TYPES[edge["type"]]
        for kind, table, end, before in ((kinds[0], edge["src"], *points[:2]), (kinds[1], edge["dst"], *points[:-3:-1])):
            if (kind, end) not in drawn:  # relations that join at a field share its symbol
                drawn.add((kind, end))
                _draw_symbol(d, kind, end, before, edge.get("color", "dark"), frame_id, groups[table])

    cur_y = top + area.h / d.sp + 40
    if legend_items:
        cur_y, _ = draw_legend_row(d, ox, cur_y, frame_id, frame_id, legend_items, total_w)

    return finalize_frame(d, frame_el, ox, oy, total_w, cur_y, mod)
