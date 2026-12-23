"""The layouts that place boxes, arrows and labels themselves: trees, states, deployments and timelines."""

from __future__ import annotations

import random
from typing import Any

import pytest

from dusk.common.errors import DuskError
from dusk.excalidraw import (
    columns_arch,
    decision_tree,
    deployment_map,
    er_schema,
    layered_arch,
    state_machine,
    swimlane_flow,
    timeline,
)
from dusk.excalidraw.checker import DEFAULT_FS, DEFAULT_SP, DEFAULT_SS, check_layout
from dusk.excalidraw.exlib import Diagram


def draw(layout: Any, **content: Any) -> Diagram:
    d = Diagram(sp=DEFAULT_SP, ss=DEFAULT_SS, fs=DEFAULT_FS)
    layout(d, 0, 0, frame_id="F", title="TITLE", **content)
    return d


def arrows(d: Diagram) -> list[list[tuple[float, float]]]:
    return [[(e["x"] + x, e["y"] + y) for x, y in e["points"]] for e in d.els if e["type"] == "arrow"]


def labels(d: Diagram) -> list[dict[str, Any]]:
    return [e for name, e in d.by_id.items() if name.startswith("lbl_")]


def overlap(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return (
        a["x"] < b["x"] + b["width"]
        and b["x"] < a["x"] + a["width"]
        and a["y"] < b["y"] + b["height"]
        and b["y"] < a["y"] + a["height"]
    )


def passes_through(points: list[tuple[float, float]], box: dict[str, Any]) -> bool:
    """Whether a path enters a box. Touching its edge, where arrows start and end, is fine."""
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        line = {"x": min(ax, bx), "y": min(ay, by), "width": abs(ax - bx), "height": abs(ay - by)}
        inner = {"x": box["x"] + 1, "y": box["y"] + 1, "width": box["width"] - 2, "height": box["height"] - 2}
        if overlap(line, inner):
            return True
    return False


def assert_readable(d: Diagram, ids: list[str]) -> None:
    """Look at arrows and labels here too, more strictly than the layout check does."""
    assert check_layout(d) == []
    boxes = [d.by_id[i] for i in ids]
    for path in arrows(d):
        assert not any(passes_through(path, box) for box in boxes)
    texts = labels(d)
    for n, label in enumerate(texts):
        assert not any(overlap(label, other) for other in [*boxes, *texts[n + 1 :]])


def random_edges(r: random.Random, ids: list[str]) -> list[dict[str, Any]]:
    names = ["", "ok", "event fired", "a longer label that has to wrap"]
    count = r.randint(2, int(len(ids) * 1.6))
    return [{"src": r.choice(ids), "dst": r.choice(ids), "label": r.choice(names)} for _ in range(count)]


@pytest.mark.parametrize("seed", range(12))
def test_state_machine_arrows_go_around_states(seed: int) -> None:
    r = random.Random(seed)
    ids = [f"s{n}" for n in range(r.randint(3, 14))]
    edges = random_edges(r, ids)
    d = draw(state_machine, states=[{"id": i} for i in ids], transitions=edges, cols=r.randint(2, 5))
    assert len(arrows(d)) == len(edges)
    assert_readable(d, ids)


@pytest.mark.parametrize("seed", range(12))
def test_deployment_map_arrows_go_around_nodes(seed: int) -> None:
    r = random.Random(seed)
    ids = [f"n{n}" for n in range(r.randint(4, 14))]
    edges = random_edges(r, ids)
    nodes = [{"id": i} for i in ids]
    zones = [
        {"nodes": nodes[:1]},
        {"label": "cloud", "nodes": nodes[1:2], "zones": [{"label": "a", "nodes": nodes[2:3]}, {"label": "b", "nodes": nodes[3:]}]},
    ]
    d = draw(deployment_map, zones=zones, edges=edges)
    assert len(arrows(d)) == len(edges)
    assert_readable(d, ids)


def test_state_machine_dots_loops_and_pairs() -> None:
    d = draw(
        state_machine,
        states=[
            {"id": "begin", "kind": "start", "row": 0, "col": 0},
            {"id": "open", "row": 0, "col": 1},
            {"id": "paid", "row": 0, "col": 2},
            {"id": "done", "kind": "end", "row": 1, "col": 2, "text": "closed"},
        ],
        transitions=[
            {"src": "begin", "dst": "open"},
            {"src": "open", "dst": "paid", "label": "pay"},
            {"src": "paid", "dst": "open", "label": "refund"},
            {"src": "open", "dst": "open", "label": "remind"},
            {"src": "paid", "dst": "done"},
        ],
    )
    assert_readable(d, ["begin", "open", "paid", "done"])
    begin, pay, refund, loop, _ = arrows(d)
    assert len(begin) == 2  # a straight line
    assert pay != refund[::-1]  # there and back do not share a line
    assert loop[0] != loop[-1] and len(loop) == 4
    assert d.by_id["begin"]["type"] == "ellipse" and "F_done_dot" in d.by_id


def test_deployment_map_draws_zones_around_their_nodes() -> None:
    d = draw(
        deployment_map,
        zones=[
            {"nodes": [{"id": "user"}]},
            {"label": "cloud", "zones": [{"label": "net", "nodes": [{"id": "api"}, {"id": "db"}]}]},
        ],
        edges=[{"src": "user", "dst": "api"}, {"src": "api", "dst": "db"}],
    )
    assert "F_zone2" not in d.by_id  # the zone without a label has no outline
    cloud, net = d.by_id["F_zone0"], d.by_id["F_zone1"]
    for inner, outer in ((net, cloud), (d.by_id["api"], net), (d.by_id["db"], net)):
        assert outer["x"] < inner["x"] and inner["x"] + inner["width"] < outer["x"] + outer["width"]
        assert outer["y"] < inner["y"] and inner["y"] + inner["height"] < outer["y"] + outer["height"]
    assert not overlap(d.by_id["user"], cloud)


def test_deployment_map_zone_is_wide_enough_for_its_name() -> None:
    d = draw(deployment_map, zones=[{"label": "a very long zone name " * 5, "nodes": [{"id": "api"}]}])
    zone, name = d.by_id["F_zone0"], d.by_id["lbl_F_zone0"]
    assert name["x"] + name["width"] < zone["x"] + zone["width"]


def test_decision_tree_places_children_below_and_apart() -> None:
    def ask(name: str, *children: dict[str, Any]) -> dict[str, Any]:
        answers = [{"label": f"a rather long answer {n}", "to": c} for n, c in enumerate(children)]
        return {"id": name, "text": f"Question {name} with Averyveryverylongunbreakableword?", "answers": answers}

    leaf = [{"id": f"leaf{n}", "text": "An outcome that takes a few words to explain"} for n in range(6)]
    root = ask("q0", ask("q1", leaf[0], leaf[1], leaf[2]), leaf[3], ask("q2", ask("q3", leaf[4]), leaf[5]))
    d = draw(decision_tree, root=root)
    ids = ["q0", "q1", "q2", "q3", *(x["id"] for x in leaf)]
    assert_readable(d, ids)
    assert len(arrows(d)) == len(ids) - 1
    assert d.by_id["q0"]["type"] == "diamond" and d.by_id["leaf0"]["type"] == "rectangle"
    assert d.by_id["q0"]["y"] < d.by_id["q1"]["y"] < d.by_id["leaf0"]["y"]
    assert d.by_id["leaf0"]["x"] < d.by_id["leaf1"]["x"] < d.by_id["leaf2"]["x"]


def test_timeline_places_bars_on_the_axis_and_stacks_overlaps() -> None:
    d = draw(
        timeline,
        periods=["Q1", "Q2", "Q3", "Q4"],
        lanes=[
            {
                "label": "Team",
                "items": [
                    {"id": "first", "text": "First", "start": 0, "end": 2},
                    {"id": "next", "text": "Next", "start": 2, "end": 3},
                    {"id": "same", "text": "At the same time", "start": 1, "end": 3},
                    {"id": "tiny", "text": "Too narrow for its text", "start": 3.9, "end": 4},
                ],
            },
            {"label": "Empty lane"},
        ],
        milestones=[{"at": 4, "text": "The end"}, {"at": 3.9, "text": "Nearly there"}, {"at": 0, "text": "Start"}],
    )
    ids = ["first", "next", "same", "tiny", "F_mark0", "F_mark1", "F_mark2"]
    assert_readable(d, ids)
    first, following, same, tiny = (d.by_id[i] for i in ids[:4])
    assert first["y"] == following["y"] != same["y"]
    assert first["width"] > 1.9 * following["width"]
    assert first["x"] + first["width"] < following["x"]
    lane = d.by_id["F_lane0"]
    beside = d.by_id["lbl_tiny"]
    assert beside["x"] + beside["width"] <= tiny["x"]  # no room on the right, so it goes on the left
    assert all(lane["x"] < e["x"] and e["x"] + e["width"] < lane["x"] + lane["width"] for e in (first, tiny))


STATES = [{"id": "a"}, {"id": "b"}]


@pytest.mark.parametrize(
    ("layout", "content", "error"),
    [
        (state_machine, {"states": [], "transitions": []}, "at least one state"),
        (state_machine, {"states": STATES, "transitions": [{"src": "a", "dst": "typo"}]}, "unknown dst 'typo'"),
        (state_machine, {"states": [STATES[0]] * 2, "transitions": []}, "used twice"),
        (state_machine, {"states": [{**s, "row": 0, "col": 0} for s in STATES], "transitions": []}, "two states at"),
        (state_machine, {"states": [{"id": "a", "kind": "stop"}], "transitions": []}, "use start, normal or end"),
        (deployment_map, {"zones": [{"label": "empty"}]}, "at least one node"),
        (deployment_map, {"zones": [{"nodes": [STATES[0]] * 2}]}, "must be unique"),
        (deployment_map, {"zones": [{"nodes": STATES}], "edges": [{"src": "x", "dst": "a"}]}, "unknown src 'x'"),
        (decision_tree, {"root": {"id": "a", "answers": [{"label": "yes", "to": {"id": "a"}}]}}, "used twice"),
        (decision_tree, {"root": {"id": "a", "answers": [{"label": "yes"}]}}, "needs a 'to'"),
        (er_schema, {"tables": []}, "at least one table"),
        (er_schema, {"tables": [{"id": "a"}, {"id": "a"}]}, "used twice"),
        (er_schema, {"tables": [{"id": "a", "col": 1}, {"id": "b"}]}, "two tables at row 0, col 1"),
        (er_schema, {"tables": [{"id": "a", "fields": [{"name": "x", "typ": "int"}]}]}, r"unknown \['typ'\]"),
        (er_schema, {"tables": [{"id": "a"}], "relations": [{"src": "a", "dst": "b.id"}]}, "'b.id' is not a table"),
        (
            er_schema,
            {"tables": [{"id": "a", "fields": ["id"]}], "relations": [{"src": "a.idd", "dst": "a"}]},
            r"no field 'idd'; fields: \['id'\]",
        ),
        (
            er_schema,
            {"tables": [{"id": "a"}], "relations": [{"src": "a", "dst": "a", "type": "1:n"}]},
            "unknown type '1:n'",
        ),
        (timeline, {"periods": [], "lanes": []}, "at least one period"),
        (timeline, {"periods": ["Q1"], "lanes": [{"items": [{"text": "x", "start": 0, "end": 2}]}]}, "from 0 to 1"),
        (timeline, {"periods": ["Q1"], "lanes": [], "milestones": [{"at": 3}]}, "use 0 to 1"),
    ],
)
def test_layouts_explain_bad_input(layout: Any, content: dict[str, Any], error: str) -> None:
    with pytest.raises(DuskError, match=error):
        draw(layout, **content)


def test_long_arrow_finds_a_way_past_a_loop_on_the_outer_edge() -> None:
    # The loop's label blocks the lines next to the boxes; the arrow must not run over the loop instead.
    ids = [f"s{n}" for n in range(8)]
    edges = [{"src": i, "dst": i, "label": "a long label on a loop"} for i in ids]
    edges += [{"src": "s0", "dst": "s7", "label": "skip"}, {"src": "s6", "dst": "s1", "label": "back"}]
    d = draw(state_machine, states=[{"id": i} for i in ids], transitions=edges, cols=2)
    assert_readable(d, ids)
    parts = [(n, a, b) for n, path in enumerate(arrows(d)) for a, b in zip(path, path[1:])]
    for n, a, b in parts:
        for m, p, q in parts:
            for axis in (0, 1):
                same_line = n < m and all(abs(v[axis] - a[axis]) < 1 for v in (b, p, q))
                low = max(min(a[1 - axis], b[1 - axis]), min(p[1 - axis], q[1 - axis]))
                high = min(max(a[1 - axis], b[1 - axis]), max(p[1 - axis], q[1 - axis]))
                assert not (same_line and high - low > 1)


def test_er_schema_divider_stays_inside_its_card() -> None:
    tables = [
        {"id": "short", "fields": ["id"]},
        {"id": "long", "name": "a table name long enough to wrap onto a second line", "fields": ["id", "name"]},
        {"id": "bare"},
    ]
    d = draw(er_schema, tables=tables)
    lines = [e for e in d.els if e["type"] == "line"]
    assert len(lines) == 2  # no divider without fields
    for name, line in zip(("short", "long"), lines):
        card = d.by_id[name]
        title, fields = [e for e in d.els if e["type"] == "text" and e["groupIds"] == card["groupIds"]]
        assert line["x"] == pytest.approx(card["x"]) and line["width"] == pytest.approx(card["width"])
        assert title["y"] + title["height"] < line["y"] < fields["y"]
        assert card["groupIds"] == line["groupIds"] != []


SHOP = [
    {"id": "users", "fields": [{"name": "id", "type": "uuid", "key": "PK"}, {"name": "email", "type": "text"}]},
    {"id": "orders", "fields": [{"name": "id", "type": "uuid", "key": "PK"}, {"name": "user_id", "type": "uuid", "key": "FK"}]},
    {"id": "public.reviews", "fields": ["PK id: int", "stars, user_id (FK)"]},
]


def field_y(d: Diagram, table: str, row: int) -> float:
    """The middle of a field, read from the text of the last column that has the names."""
    group = d.by_id[table]["groupIds"]
    column = next(e for e in d.els if e["type"] == "text" and e["groupIds"] == group and "id" in e["text"].split("\n")[0])
    return column["y"] + (row + 0.5) * column["height"] / (column["text"].count("\n") + 1)


def test_er_schema_links_fields_and_joins_links_to_the_same_field() -> None:
    relations = [
        {"src": "orders.user_id", "dst": "users.id", "type": "many-to-one"},
        {"src": "public.reviews.user_id", "dst": "users.id", "type": "many-to-one"},
    ]
    d = draw(er_schema, tables=SHOP, relations=relations)
    assert_readable(d, ["users", "orders", "public.reviews"])
    first, second = arrows(d)
    assert first[0][1] == pytest.approx(field_y(d, "orders", 1), abs=1)
    assert second[0][1] == pytest.approx(field_y(d, "public.reviews", 1), abs=1)
    assert first[-1] == pytest.approx(second[-1])
    assert first[-1][1] == pytest.approx(field_y(d, "users", 0), abs=1)


def test_er_schema_shows_fields_in_columns() -> None:
    d = draw(er_schema, tables=SHOP[:2])
    group = d.by_id["orders"]["groupIds"]
    texts = [e for e in d.els if e["type"] == "text" and e["groupIds"] == group]
    assert [t["text"] for t in texts] == ["ORDERS", "PK\nFK", "id\nuser_id", "uuid\nuuid"]
    keys, names, types = texts[1:]
    assert keys["x"] + keys["width"] < names["x"] and names["x"] + names["width"] < types["x"]


@pytest.mark.parametrize(
    ("kind", "symbol_lines", "head"),
    [(None, 0, "arrow"), ("one-to-one", 2, None), ("many-to-one", 3, None), ("many-to-many", 4, None)],
)
def test_er_schema_relation_ends(kind: str | None, symbol_lines: int, head: str | None) -> None:
    d = draw(er_schema, tables=SHOP[:2], relations=[{"src": "orders", "dst": "users", "type": kind}])
    dividers = 2
    assert sum(e["type"] == "line" for e in d.els) == dividers + symbol_lines
    assert [e["endArrowhead"] for e in d.els if e["type"] == "arrow"] == [head]


@pytest.mark.parametrize("seed", range(8))
def test_er_schema_relations_go_around_tables(seed: int) -> None:
    r = random.Random(seed)
    ids = [f"t{n}" for n in range(r.randint(2, 7))]
    tables = [{"id": i, "fields": ["id", *(f"f{n}" for n in range(r.randint(1, 6)))]} for i in ids]
    relations = [{"src": f"{r.choice(ids)}.f0", "dst": f"{r.choice(ids)}.id"} for _ in range(6)]
    relations += [{"src": r.choice(ids), "dst": r.choice(ids), "label": "owns"}]
    assert_readable(draw(er_schema, tables=tables, relations=relations), ids)


def same_line_gap(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    """The smallest gap between two paths where they run on one straight line. Below 0, they overlap."""
    gaps = [float("inf")]
    for p, q in zip(a, a[1:]):
        for r, s in zip(b, b[1:]):
            for along, across in ((0, 1), (1, 0)):
                if max(abs(p[across] - v[across]) for v in (q, r, s)) < 0.5:
                    gaps.append(max(min(p[along], q[along]), min(r[along], s[along]))
                                - min(max(p[along], q[along]), max(r[along], s[along])))  # fmt: skip
    return min(gaps)


@pytest.mark.parametrize("seed", (6, 8, 9, 13, 15, 16))
def test_er_schema_unrelated_links_do_not_look_joined(seed: int) -> None:
    r = random.Random(seed)
    ids = [f"t{n}" for n in range(9)]
    tables = [{"id": i, "fields": ["id", *(f"f{n}" for n in range(5))]} for i in ids]
    relations = [{"src": f"{r.choice(ids)}.f{r.randrange(5)}", "dst": f"{r.choice(ids)}.id"} for _ in range(14)]
    paths = arrows(draw(er_schema, tables=tables, relations=relations))
    for n, (path, link) in enumerate(zip(paths, relations)):
        for other, other_link in zip(paths[:n], relations):
            if not {link["src"], link["dst"]} & {other_link["src"], other_link["dst"]}:
                assert same_line_gap(path, other) > 20


@pytest.mark.parametrize("seed", range(12))
def test_columns_and_lanes_arrows_go_around_boxes(seed: int) -> None:
    r = random.Random(seed)
    ids = [f"n{n}" for n in range(r.randint(4, 12))]
    edges = random_edges(r, ids)
    nodes = [{"id": i, "text": r.choice(["Short", "Two\nlines", "Text that wraps over a few lines in its box"])} for i in ids]
    columns = [{"title": f"COLUMN {n}", "nodes": nodes[n::3]} for n in range(3)]
    d = draw(columns_arch, columns=columns, edges=edges, foundation={"id": "base", "text": "Base"})
    assert len(arrows(d)) == len(edges)
    assert_readable(d, [*ids, "base"])
    lanes = [{"label": f"Lane {n}", "steps": nodes[n::3]} for n in range(3)]
    d = draw(swimlane_flow, lanes=lanes, edges=edges)
    assert len(arrows(d)) == len(edges)
    assert_readable(d, ids)


def test_columns_and_lanes_keep_what_an_edge_asks_for() -> None:
    nodes = [{"id": "a", "text": "One line"}, {"id": "b", "text": "Three\nlines\nof text"}]
    edges = [
        {"src": "a", "dst": "b", "label": "goes"},
        {"src": "a", "dst": "b", "sides": "b,b", "head": None, "tail": "arrow"},
        {"src": "a", "dst": "b", "via": [(300, 900)]},
        {"src": "a", "dst": "typo"},
    ]
    columns = {"columns": [{"nodes": [node]} for node in nodes]}
    for layout, content in ((columns_arch, columns), (swimlane_flow, {"lanes": [{"label": "L", "steps": nodes}]})):
        d = draw(layout, **content, edges=edges)
        level, below, own_path = arrows(d)
        assert len(level) == 2 and level[0][1] == pytest.approx(level[1][1])  # no small step between the boxes
        assert below[0][1] == pytest.approx(d.by_id["a"]["y"] + d.by_id["a"]["height"])
        assert below[-1][1] == pytest.approx(d.by_id["b"]["y"] + d.by_id["b"]["height"])
        assert len(own_path) == 3
        heads = [(e["startArrowhead"], e["endArrowhead"]) for e in d.els if e["type"] == "arrow"]
        assert heads == [(None, "arrow"), ("arrow", None), (None, "arrow")]


def test_layered_arch_boxes_fill_their_layer() -> None:
    layers = [{"label": f"L{n}", "nodes": [{"id": f"n{n}_{i}"} for i in range(n)]} for n in (1, 2, 5)]
    d = draw(layered_arch, layers=layers, side_rail={"label": "Rail", "nodes": [{"id": "r1"}, {"id": "r2"}]})
    assert check_layout(d) == []
    rows = [("F_band_0", ["n1_0"]), ("F_band_1", ["n2_0", "n2_1"]), ("F_band_2", ["n5_0", "n5_4"]), ("F_rail", ["r1"])]
    for outline, ids in rows:
        band, first, last = d.by_id[outline], d.by_id[ids[0]], d.by_id[ids[-1]]
        before = first["x"] - band["x"]
        after = band["x"] + band["width"] - last["x"] - last["width"]
        assert before == pytest.approx(after) and before > 0
