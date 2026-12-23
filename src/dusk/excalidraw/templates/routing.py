"""Find paths for arrows that go around boxes, and places for their labels.

Used by layouts where any box may connect to any other. All positions here are in pixels.

Paths run along a grid of lines through the free space between the boxes. The search prefers
short paths with few bends. It avoids running on top of an earlier arrow, and never enters a box.
"""

from __future__ import annotations

import heapq
import itertools
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Container
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from dusk.common.errors import DuskError
from dusk.excalidraw.exlib import Diagram
from dusk.excalidraw.templates.building_blocks import draw_label

STUB = 36.0  # straight run at each end, long enough for the arrowhead
TRACK = 18.0  # distance between neighbouring arrows
CLEAR = 20.0  # no arrow comes closer to a box than this
BEND, CROSS = 80.0, 60.0
BLOCK = 300.0  # for passing right in front of a spot where another arrow has to start or end
SHARE = 50000.0  # running on top of another arrow is worse than any detour
SPREAD = 60.0  # wide spaces get a line at least this often
GROW = (1.0, 1.3, 1.7, 2.2, 3.0)
MEET = 40.0  # two arrows on one straight line look like a single one when the gap is smaller than this
UNCLEAR = 10  # how bad that is, on the scale of the next line
SERIOUS = 100  # an unreadable label or a doubled arrow, against 1 for a label that hides part of an arrow
STEPS = ((1, 0), (0, 1), (-1, 0), (0, -1))  # right, down, left, up
SIDES = {"r": 0, "b": 1, "l": 2, "t": 3}

Point = tuple[float, float]


class Rect(NamedTuple):
    x: float
    y: float
    w: float
    h: float

    def grown(self, by: float) -> Rect:
        return Rect(self.x - by, self.y - by, self.w + 2 * by, self.h + 2 * by)

    def overlaps(self, other: Rect) -> bool:
        return (
            self.x < other.x + other.w
            and other.x < self.x + self.w
            and self.y < other.y + other.h
            and other.y < self.y + self.h
        )


@dataclass
class Placement:
    """Where a layout puts its boxes, before the arrows are drawn."""

    boxes: dict[str, Rect]
    one_port: set[str] = field(default_factory=set)  # round boxes: arrows meet the middle of a side
    keep_clear: list[Rect] = field(default_factory=list)  # text that arrows must not cross
    borders: list[Rect] = field(default_factory=list)  # outlines: fine to cross, not to follow
    starts: dict[int, Point] = field(default_factory=dict)  # edge number: spot inside its box to leave level with
    ends: dict[int, Point] = field(default_factory=dict)  # the same for the box it goes to
    level_gap: float = TRACK  # moves a second arrow from one spot up or down; 0 keeps each exactly level instead
    joins: dict[int, frozenset[str]] = field(default_factory=dict)  # edges with a name in common may share a line
    touch_cost: float = 0.0  # for a corner on another arrow, where it is unclear which arrow goes where
    straight: bool = False  # arrows may also leave a box level with the other one, to avoid a small step
    sides: dict[int, tuple[str, str]] = field(default_factory=dict)  # edge number: sides to leave and arrive at


@dataclass
class Route:
    points: list[Point]
    sides: str
    label: Rect | None = None


class _Port(NamedTuple):
    side: str
    at: float
    point: Point
    node: tuple[int, int]
    cost: float


class _Grid:
    def __init__(self, place: Placement, label_w: float) -> None:
        """`label_w` is the widest label, so that arrows can also pass outside the outermost ones."""
        self.place = place
        self.outside = label_w + STUB + TRACK * 3
        self.xs = self._lines([(r.x, r.w) for r in place.boxes.values()], self.outside)
        spots = [*place.starts.values(), *place.ends.values()]
        self.shifts = (0.0, -place.level_gap, place.level_gap) if place.level_gap else (0.0,)
        levels = [y + by for _, y in spots for by in self.shifts]
        self.ys = self._lines([(r.y, r.h) for r in place.boxes.values()], self.outside, levels, not place.level_gap)
        self.shut: set[tuple[int, int, int]] = set()  # (x, y, 0 = step right or 1 = step down)
        for rect, by in [(r, CLEAR) for r in place.boxes.values()] + [(r, 4.0) for r in place.keep_clear]:
            self._close(rect.grown(by))
        self.along = self._border_steps()
        # What earlier arrows took, each with the names that let another arrow join them there.
        self.used: dict[tuple[int, int, int], list[frozenset[str]]] = {}
        self.visited: dict[tuple[int, int], list[frozenset[str]]] = {}
        self.corners: dict[Point, list[frozenset[str]]] = {}
        self.ahead: dict[tuple[int, int, int], list[frozenset[str]]] = {}  # (x, y, way): who runs there in line
        self.ports_used: dict[tuple[str, str, float], list[frozenset[str]]] = {}
        self.exits: dict[tuple[int, int], list[frozenset[str]]] = {}  # spots in front of the boxes: who needs them
        self.names: frozenset[str] = frozenset()  # of the arrow being routed

    @staticmethod
    def _lines(
        spans: list[tuple[float, float]], outside: float, levels: list[float] | None = None, exact: bool = False
    ) -> list[float]:
        """Return where lines run in one direction. `exact` gives `levels` priority over the ports of boxes."""
        ports = sorted({round(start + size * f, 3) for start, size in spans for f in (0.5, 0.25, 0.75)})
        lines, more = ([], [*(levels or []), *ports]) if exact else (ports, levels or [])
        for v in more:
            if all(abs(near - v) >= TRACK / 2 for near in lines):
                lines.append(round(v, 3))
        lines.sort()
        for k in range(3):
            for start, size in spans:
                for v in (start - STUB - TRACK * k, start + size + STUB + TRACK * k):
                    i = bisect_left(lines, v)
                    if all(abs(near - v) >= TRACK / 2 for near in lines[max(0, i - 1) : i + 1]):
                        lines.insert(i, round(v, 3))
        for k in range(3):
            lines.insert(0, min(start for start, _ in spans) - outside - TRACK * k)
            lines.append(max(start + size for start, size in spans) + outside + TRACK * k)
        for low, high in list(zip(lines, lines[1:])):
            extra = int((high - low) // SPREAD)
            lines += [round(low + (high - low) * n / (extra + 1), 3) for n in range(1, extra + 1)]
        return sorted(lines)

    def _close(self, r: Rect) -> None:
        xs, ys = self.xs, self.ys
        for yi in range(bisect_right(ys, r.y), bisect_left(ys, r.y + r.h)):
            for xi in range(max(0, bisect_right(xs, r.x) - 1), min(len(xs) - 1, bisect_left(xs, r.x + r.w))):
                self.shut.add((xi, yi, 0))
        for xi in range(bisect_right(xs, r.x), bisect_left(xs, r.x + r.w)):
            for yi in range(max(0, bisect_right(ys, r.y) - 1), min(len(ys) - 1, bisect_left(ys, r.y + r.h))):
                self.shut.add((xi, yi, 1))

    def keep_free(self, area: Rect) -> None:
        self.place.keep_clear.append(area)
        self._close(area.grown(4.0))

    def _border_steps(self) -> set[tuple[int, int, int]]:
        near = TRACK / 2
        out: set[tuple[int, int, int]] = set()
        for r in self.place.borders:
            x_in = range(bisect_left(self.xs, r.x), bisect_right(self.xs, r.x + r.w))
            y_in = range(bisect_left(self.ys, r.y), bisect_right(self.ys, r.y + r.h))
            for edge in (r.y, r.y + r.h):
                for yi in range(bisect_left(self.ys, edge - near), bisect_right(self.ys, edge + near)):
                    out.update((xi, yi, 0) for xi in x_in)
            for edge in (r.x, r.x + r.w):
                for xi in range(bisect_left(self.xs, edge - near), bisect_right(self.xs, edge + near)):
                    out.update((xi, yi, 1) for yi in y_in)
        return out

    def _nearest(self, lines: list[float], v: float) -> int:
        i = bisect_left(lines, v)
        return min((j for j in (i - 1, i) if 0 <= j < len(lines)), key=lambda j: abs(lines[j] - v))

    def _taken(self, users: list[frozenset[str]] | None) -> bool:
        """Whether an arrow that this one may not join is there."""
        return users is not None and any(self.names.isdisjoint(names) for names in users)

    def _level_parts(self, box: str, other: str, side: str) -> list[float]:
        """Return how far along a side the usual spots of the other box are, if they are level with this side."""
        a, b = self.place.boxes[box], self.place.boxes[other]
        start, size, from_, length = (a.y, a.h, b.y, b.h) if side in "lr" else (a.x, a.w, b.x, b.w)
        spots = [from_ + length * part for part in ((0.5,) if other in self.place.one_port else (0.5, 0.25, 0.75))]
        return [(spot - start) / size for spot in spots if start + CLEAR <= spot <= start + size - CLEAR]

    def ports(self, box: str, other: str) -> list[_Port]:
        r = self.place.boxes[box]
        single = box in self.place.one_port
        usual = (0.5,) if single else (0.5, 0.25, 0.75)
        found = []
        for side in SIDES:
            more = self._level_parts(box, other, side) if self.place.straight and not single and box != other else []
            for part in (*usual, *more):
                at, cost = part, 0.0 if part == 0.5 else 30.0
                if side in "lr":
                    line = self.ys[self._nearest(self.ys, r.y + r.h * at)]
                    if abs(line - r.y - r.h * at) > 0.01:  # an exact level took its place
                        at = (line - r.y) / r.h
                if self._taken(self.ports_used.get((box, side, at))):
                    cost += 150.0 if single else SHARE
                elif more and self._is_near_used(box, side, at):
                    cost += SHARE
                if side in "tb":
                    point = (r.x + r.w * at, r.y if side == "t" else r.y + r.h)
                    out = point[1] + (-STUB if side == "t" else STUB)
                    node = (self._nearest(self.xs, point[0]), self._nearest(self.ys, out))
                else:
                    point = (r.x if side == "l" else r.x + r.w, r.y + r.h * at)
                    out = point[0] + (-STUB if side == "l" else STUB)
                    node = (self._nearest(self.xs, out), self._nearest(self.ys, point[1]))
                if self._taken(self.exits.get(node)):
                    cost += BLOCK
                end = Rect(self.xs[node[0]], self.ys[node[1]], 0, 0)
                if not any(end.overlaps(k.grown(4.0)) for k in self.place.keep_clear):
                    found.append(_Port(side, at, point, node, cost))
        return found

    def _is_near_used(self, box: str, side: str, at: float) -> bool:
        r = self.place.boxes[box]
        size = r.h if side in "lr" else r.w
        return any(
            abs(used - at) * size < TRACK and self._taken(names)
            for (name, used_side, used), names in self.ports_used.items()
            if (name, used_side) == (box, side)
        )

    def ports_level_with(self, box: str, spot: Point) -> list[_Port]:
        """Return the ports left and right of a spot in the box, and just above and below those."""
        r = self.place.boxes[box]
        found: dict[tuple[str, float], _Port] = {}
        for by in self.shifts:
            yi = self._nearest(self.ys, spot[1] + by)
            line = self.ys[yi]
            if not r.y + CLEAR <= line <= r.y + r.h - CLEAR:
                continue
            # Named like the port that `ports` has there, if any, so that both count as the same one.
            at = next((f for f in (0.5, 0.25, 0.75) if abs(r.y + r.h * f - line) < 0.01), (line - r.y) / r.h)
            for side, x, out in (("l", r.x, -STUB), ("r", r.x + r.w, STUB)):
                cost = abs(x - spot[0]) + (0.0 if by == 0.0 else 40.0)
                cost += SHARE if self._taken(self.ports_used.get((box, side, at))) else 0.0
                node = (self._nearest(self.xs, x + out), yi)
                found.setdefault((side, at), _Port(side, at, (x, line), node, cost))
        return list(found.values())

    def keep_exits(self, edges: list[dict[str, Any]]) -> None:
        """Note the spots that arrows with a fixed height need, so that others leave them free."""
        for spots, end in ((self.place.starts, "src"), (self.place.ends, "dst")):
            for n, spot in spots.items():
                for port in self.ports_level_with(edges[n][end], spot):
                    self.exits.setdefault(port.node, []).append(self.place.joins.get(n, frozenset()))

    def _step(self, x: int, y: int, way: int) -> tuple[int, int, tuple[int, int, int], float] | None:
        dx, dy = STEPS[way]
        nx, ny = x + dx, y + dy
        if not (0 <= nx < len(self.xs) and 0 <= ny < len(self.ys)):
            return None
        key = (min(x, nx), min(y, ny), way % 2)
        if key in self.shut:
            return None
        length = abs(self.xs[nx] - self.xs[x]) + abs(self.ys[ny] - self.ys[y])
        cost = length * (4 if key in self.along else 1)
        if self._taken(self.used.get(key)):
            cost += SHARE
        if self._taken(self.visited.get((nx, ny))):
            cost += CROSS
        if self._taken(self.exits.get((nx, ny))):
            cost += BLOCK
        return nx, ny, key, cost

    def _touch(self, x: int, y: int, way: int, new_way: int) -> float:
        """Return the cost of a corner on another arrow. Two arrows that go straight across are fine."""
        if not self.place.touch_cost:
            return 0.0
        turns = way != new_way
        others = self.visited.get((x, y)) if turns else self.corners.get((self.xs[x], self.ys[y]))
        unclear = self._taken(others) or (turns and self._meets(x, y, way, new_way))
        return self.place.touch_cost if unclear else 0.0

    def _meets(self, x: int, y: int, way: int, new_way: int) -> bool:
        """Whether another arrow goes on where this one turns off, or came from where it turns to.

        Both then look like one straight line that has a branch.
        """
        return self._taken(self.ahead.get((x, y, way))) or self._taken(self.ahead.get((x, y, (new_way + 2) % 4)))

    def _note_ahead(self, x: int, y: int, way: int) -> None:
        """Note at every spot up to MEET before this one, in line with it, that an arrow goes on from here."""
        dx, dy = STEPS[way]
        start_x, start_y = self.xs[x], self.ys[y]
        while 0 <= x < len(self.xs) and 0 <= y < len(self.ys):
            if abs(self.xs[x] - start_x) + abs(self.ys[y] - start_y) >= MEET:
                break
            self.ahead.setdefault((x, y, way), []).append(self.names)
            x, y = x - dx, y - dy

    def find(self, src: str, dst: str, n: int) -> tuple[Route, int]:
        """Return the best path for edge `n`, and how bad it is: 0 if it is clear which way it goes."""
        self.names = self.place.joins.get(n, frozenset())
        start, end_at = self.place.starts.get(n), self.place.ends.get(n)
        starts = self.ports(src, dst) if start is None else self.ports_level_with(src, start)
        goals = self.ports(dst, src) if end_at is None else self.ports_level_with(dst, end_at)
        if n in self.place.sides:
            leave, arrive = self.place.sides[n]
            starts = [port for port in starts if port.side == leave] or starts
            goals = [port for port in goals if port.side == arrive] or goals
        target = self.place.boxes[dst].grown(STUB + TRACK)
        at_goal: dict[tuple[int, int], list[_Port]] = {}
        for port in goals:
            at_goal.setdefault(port.node, []).append(port)

        def left_to_go(x: int, y: int) -> float:
            px, py = self.xs[x], self.ys[y]
            dx = max(target.x - px, 0.0, px - target.x - target.w)
            return dx + max(target.y - py, 0.0, py - target.y - target.h)

        order = itertools.count()
        heap: list[tuple[Any, ...]] = []
        best: dict[tuple[Any, ...], float] = {}
        came: dict[tuple[Any, ...], tuple[Any, ...]] = {}
        for port in starts:
            # A self-loop must not end where it began, so its state remembers the first port.
            state = (*port.node, SIDES[port.side], port if src == dst else None)
            if port.cost < best.get(state, float("inf")):
                best[state] = port.cost
                came[state] = (None, port)
                heapq.heappush(heap, (port.cost + left_to_go(*port.node), next(order), port.cost, state))
        while heap:
            _, _, cost, state = heapq.heappop(heap)
            if state[0] == "end":
                return self._finish(src, dst, state, came)
            if cost > best[state]:
                continue
            x, y, way, first = state
            for port in at_goal.get((x, y), ()):
                inward = (SIDES[port.side] + 2) % 4
                if (inward - way) % 4 == 2 or (first and (first.side, first.at) == (port.side, port.at)):
                    continue
                total = cost + port.cost + (BEND if inward != way else 0.0) + self._touch(x, y, way, inward)
                end = ("end", port)
                if total < best.get(end, float("inf")):
                    best[end], came[end] = total, (state, port)
                    heapq.heappush(heap, (total, next(order), total, end))
            for turn in (0, 1, 3):
                new_way = (way + turn) % 4
                step = self._step(x, y, new_way)
                if step is None:
                    continue
                nx, ny, _, extra = step
                total = cost + extra + (BEND if turn else 0.0) + self._touch(x, y, way, new_way)
                new = (nx, ny, new_way, first)
                if total < best.get(new, float("inf")):
                    best[new], came[new] = total, (state, None)
                    heapq.heappush(heap, (total + left_to_go(nx, ny), next(order), total, new))
        raise DuskError(f"no free path for the arrow from {src!r} to {dst!r}; give the boxes more space")

    def _finish(
        self, src: str, dst: str, end: tuple[Any, ...], came: dict[tuple[Any, ...], tuple[Any, ...]]
    ) -> tuple[Route, int]:
        state, last = came[end]
        nodes = []
        while True:
            nodes.append((state[0], state[1]))
            before, port = came[state]
            if before is None:
                first = port
                break
            state = before
        nodes.reverse()
        ways = [SIDES[first.side], *(_way(a, b) for a, b in zip(nodes, nodes[1:])), (SIDES[last.side] + 2) % 4]
        unclear = sum(self._touch(*node, *turn) > 0 for node, turn in zip(nodes, zip(ways, ways[1:])))
        shared = False
        for (ax, ay), (bx, by) in zip(nodes, nodes[1:]):
            key = (min(ax, bx), min(ay, by), 0 if ay == by else 1)
            shared = shared or self._taken(self.used.get(key))
            self.used.setdefault(key, []).append(self.names)
            if self.place.touch_cost:
                way = _way((ax, ay), (bx, by))
                self._note_ahead(ax, ay, way)
                self._note_ahead(bx, by, (way + 2) % 4)
        for node in nodes:
            self.visited.setdefault(node, []).append(self.names)
        for box, port in ((src, first), (dst, last)):
            if self.place.touch_cost:
                self._note_ahead(*port.node, (SIDES[port.side] + 2) % 4)
            key = (box, port.side, port.at)
            shared = shared or (box not in self.place.one_port and self._taken(self.ports_used.get(key)))
            self.ports_used.setdefault(key, []).append(self.names)
        points = [first.point, *((self.xs[x], self.ys[y]) for x, y in nodes), last.point]
        corners = _corners(points)
        for corner in corners[1:-1]:
            self.corners.setdefault(corner, []).append(self.names)
        return Route(corners, f"{first.side}:{first.at},{last.side}:{last.at}"), SERIOUS * shared + UNCLEAR * unclear


def _way(a: tuple[int, int], b: tuple[int, int]) -> int:
    return STEPS.index(((b[0] > a[0]) - (b[0] < a[0]), (b[1] > a[1]) - (b[1] < a[1])))


def split_edges(edges: list[dict[str, Any]], boxes: Container[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return the edges to route between these boxes, and the others.

    The others have a path of their own in `via`, or an end that is not one of the boxes.
    """
    routed = [e for e in edges if e["src"] in boxes and e["dst"] in boxes and not e.get("via")]
    return routed, [e for e in edges if e not in routed]


def wanted_sides(edges: list[dict[str, Any]]) -> dict[int, tuple[str, str]]:
    """Return the sides that edges ask for, such as "r,l", by edge number."""
    return {n: tuple(s.strip()[0] for s in e["sides"].split(",")) for n, e in enumerate(edges) if e.get("sides")}


def _corners(points: list[Point]) -> list[Point]:
    """Drop the points where the path goes straight on."""
    out = [points[0]]
    for prev, here, after in zip(points, points[1:], points[2:]):
        straight_x = abs(prev[0] - here[0]) < 0.01 and abs(here[0] - after[0]) < 0.01
        straight_y = abs(prev[1] - here[1]) < 0.01 and abs(here[1] - after[1]) < 0.01
        if not (straight_x or straight_y) and here != out[-1]:
            out.append(here)
    return [*out, points[-1]]


def segments(points: list[Point]) -> list[Rect]:
    """Return each straight part of a path as a rectangle without thickness."""
    return [
        Rect(min(a[0], b[0]), min(a[1], b[1]), abs(a[0] - b[0]), abs(a[1] - b[1]))
        for a, b in zip(points, points[1:])
    ]


def _place_label(
    size: tuple[float, float], routes: list[Route], place: Placement, labels: list[Rect], joined: list[Route]
) -> tuple[Rect, int]:
    """Return the best spot next to the first route, and how bad it is: 0 if it covers nothing.

    It stays off the parts that the route shares with a `joined` one, where it could belong to either.
    """
    shared = [s.grown(1) for r in joined for s in segments(r.points)]
    w, h = size
    solid = [*place.boxes.values(), *place.keep_clear, *labels]
    lines = [s for r in routes for s in segments(r.points)]
    best: tuple[float, Rect, int] | None = None
    for seg in segments(routes[0].points):
        flat = seg.h < seg.w
        length = max(seg.w, seg.h)
        for at in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8, 0.1, 0.9):
            x, y = seg.x + seg.w * at, seg.y + seg.h * at
            unclear = 200.0 * any(part.overlaps(Rect(x, y, 0.1, 0.1)) for part in shared)
            spots = (
                [Rect(x - w / 2, y - h - 4, w, h), Rect(x - w / 2, y + 4, w, h)]
                if flat
                else [Rect(x + 6, y - h / 2, w, h), Rect(x - w - 6, y - h / 2, w, h)]
            )
            for second, spot in enumerate(spots):
                covers = any(spot.grown(3).overlaps(o) for o in solid)
                score = 10000.0 * covers + unclear + abs(at - 0.5) * 20 + second * 2 - min(length, 400.0) / 40
                score += 10.0 if flat and w > length else 0.0
                hidden = sum(1 for line in lines if spot.overlaps(line))
                score += 100.0 * hidden
                score += sum(15.0 for b in place.borders if _crosses_border(spot, b))
                if best is None or score < best[0]:
                    best = (score, spot, SERIOUS * covers + (hidden > 0))
    assert best is not None
    return best[1], best[2]


def _crosses_border(spot: Rect, border: Rect) -> bool:
    inside = (
        border.x <= spot.x
        and border.y <= spot.y
        and spot.x + spot.w <= border.x + border.w
        and spot.y + spot.h <= border.y + border.h
    )
    return spot.overlaps(border) and not inside


def _route_all(
    place: Placement, edges: list[dict[str, Any]], sizes: list[tuple[float, float] | None]
) -> tuple[list[Route], int]:
    grid = _Grid(place, max((size[0] for size in sizes if size), default=0.0))
    if place.joins:
        grid.keep_exits(edges)

    def distance(n: int) -> float:
        a, b = place.boxes[edges[n]["src"]], place.boxes[edges[n]["dst"]]
        return abs(a.x + a.w / 2 - b.x - b.w / 2) + abs(a.y + a.h / 2 - b.y - b.h / 2)

    labels: list[Rect] = []
    found: dict[int, Route] = {}
    problems = 0

    def add_label(n: int) -> None:
        nonlocal problems
        size = sizes[n]
        if size is not None:
            routes = [found[n], *(route for m, route in found.items() if m != n)]
            names = place.joins.get(n, frozenset())
            joined = [found[m] for m in found if m != n and names & place.joins.get(m, frozenset())]
            found[n].label, badness = _place_label(size, routes, place, labels, joined)
            labels.append(found[n].label)
            problems += badness

    # Short arrows first: they get the direct lines, and long ones go around them.
    order = sorted(range(len(edges)), key=distance)
    loops = [n for n in order if edges[n]["src"] == edges[n]["dst"]]
    for n in order:
        found[n], badness = grid.find(edges[n]["src"], edges[n]["dst"], n)
        problems += badness
        if n in loops:
            # A loop is too short to offer its label a second spot, so keep this one free.
            add_label(n)
            if found[n].label:
                grid.keep_free(found[n].label)
    for n in range(len(edges)):
        if n not in loops:
            add_label(n)
    return [found[n] for n in range(len(edges))], problems


def place_and_route(
    arrange: Callable[[float], Placement],
    edges: list[dict[str, Any]],
    sizes: list[tuple[float, float] | None],
) -> tuple[Placement, list[Route], float]:
    """Route every edge. Where arrows or labels do not fit, ask `arrange` for wider gaps and retry.

    `arrange` gets the factor to widen its gaps by. Returns the placement used, one route per
    edge, and that factor.
    """
    best: tuple[int, Placement, list[Route], float] | None = None
    for factor in GROW:
        place = arrange(factor)
        try:
            routes, problems = _route_all(place, edges, sizes)
        except DuskError:
            if best is None and factor == GROW[-1]:
                raise
            continue
        if best is None or problems < best[0]:
            best = (problems, place, routes, factor)
        if problems == 0:
            break
    assert best is not None
    return best[1], best[2], best[3]


def bounds(place: Placement, routes: list[Route]) -> Rect:
    """Return the area that everything takes up."""
    rects = [*place.boxes.values(), *place.keep_clear, *place.borders]
    for r in routes:
        rects += segments(r.points)
        if r.label:
            rects.append(r.label)
    x, y = min(r.x for r in rects), min(r.y for r in rects)
    return Rect(x, y, max(r.x + r.w for r in rects) - x, max(r.y + r.h for r in rects) - y)


def draw_routes(
    d: Diagram,
    edges: list[dict[str, Any]],
    routes: list[Route],
    labels: list[str],
    dx: float,
    dy: float,
    font_px: int,
    frame_id: str,
) -> None:
    """Draw every arrow, then every label on top, moved by (dx, dy) pixels."""
    for edge, route in zip(edges, routes):
        d.arrow(
            edge["src"],
            edge["dst"],
            sides=route.sides,
            via=[((x + dx) / d.sp, (y + dy) / d.sp) for x, y in route.points[1:-1]] or None,
            dashed=bool(edge.get("dashed", False)),
            color=edge.get("color", "dark"),
            sw=edge.get("sw", 1),
            head=edge.get("head", "arrow"),
            tail=edge.get("tail"),
            frame=frame_id,
        )
    for n, (edge, route, text) in enumerate(zip(edges, routes, labels)):
        if route.label:
            x, y = route.label.x + dx, route.label.y + dy
            draw_label(d, f"{frame_id}_e{n}", x, y, text, font_px, edge.get("color", "dark"), frame_id)
