"""The layouts that place boxes, arrows and labels themselves: trees, states, deployments and timelines."""

from __future__ import annotations

import random
from typing import Any

import pytest

from dusk.core.vault import VaultError
from dusk.excalidraw import (
    UI,
    decision_tree,
    deployment_map,
    er_schema,
    layered_arch,
    state_machine,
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
    """The layout check does not look at arrows or labels, so look at them here."""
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
        (timeline, {"periods": [], "lanes": []}, "at least one period"),
        (timeline, {"periods": ["Q1"], "lanes": [{"items": [{"text": "x", "start": 0, "end": 2}]}]}, "from 0 to 1"),
        (timeline, {"periods": ["Q1"], "lanes": [], "milestones": [{"at": 3}]}, "use 0 to 1"),
    ],
)
def test_layouts_explain_bad_input(layout: Any, content: dict[str, Any], error: str) -> None:
    with pytest.raises(VaultError, match=error):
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
        text = next(e for e in d.els if e.get("containerId") == card["id"])
        assert line["x"] == pytest.approx(card["x"]) and line["width"] == pytest.approx(card["width"])
        line_h = text["height"] / (text["text"].count("\n") + 1)
        row = (line["y"] - text["y"]) / line_h
        assert text["text"].split("\n")[int(row)] == ""  # it crosses the empty line, not the words
        assert card["groupIds"] == text["groupIds"] == line["groupIds"] != []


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


@pytest.mark.parametrize("shell", ["browser", "slack"])
def test_ui_windows_have_no_square_fill_in_their_round_corners(shell: str) -> None:
    d = Diagram(sp=DEFAULT_SP, ss=DEFAULT_SS, fs=DEFAULT_FS)
    d.frame("F", 0, 0, 1000, 1000, "f")
    ui = UI(d, "F", "u")
    if shell == "browser":
        top = ui.browser(50, 50, 900, 600, "example.com", name="window")
        ui.app_nav(50, top, 594)
    else:
        ui.slack_shell(50, 50, 900, 600, "# ops", name="window")
    ui.finish(800)  # longer than first drawn
    x, y, w, h = (d.by_id["window"][k] for k in ("x", "y", "width", "height"))
    assert y + h == 800
    square = [e for e in d.els if e["type"] == "rectangle" and e["roundness"] is None]
    small = [e for e in d.els if e["type"] == "rectangle" and e["roundness"] and min(e["width"], e["height"]) <= 128]
    for cx, cy in ((x, y), (x + w, y), (x, y + h), (x + w, y + h)):
        for e in square + small:  # a small round shape has a tighter curve, so it would stick out too
            assert not (abs(e["x"] - cx) < 1 or abs(e["x"] + e["width"] - cx) < 1) or not (
                abs(e["y"] - cy) < 1 or abs(e["y"] + e["height"] - cy) < 1
            )
