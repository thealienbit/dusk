from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from dusk.common.errors import DuskError
from dusk.excalidraw import runner
from dusk.excalidraw.checker import DEFAULT_FS, DEFAULT_SP, DEFAULT_SS, check_layout
from dusk.excalidraw.exlib import Diagram, wrap
from dusk.excalidraw.reader import load_excalidraw_scene
from dusk.excalidraw.runner import build_diagrams, check_diagrams, discover_diagrams
from dusk.excalidraw.templates import (
    columns_arch,
    er_schema,
    layered_arch,
    sequence_flow,
    swimlane_flow,
)
from dusk.registry import Registry
from dusk.scaffold import init_project


def _write_sample_module(diagrams_dir: Path, overlap: bool = False) -> None:
    second_x = 120 if overlap else 420
    (diagrams_dir / "arch.py").write_text(
        f"""
W, H = 1400, 600

def build(d, ox, oy, F="F_arch"):
    d.frame(F, ox, oy, W, H, "Architecture")
    d.box("api", ox + 60, oy + 120, 260, 120, "API Gateway", fill="blue", frame=F)
    d.box("db", ox + {second_x}, oy + 120, 260, 120, "Postgres DB", fill="green", frame=F)
    d.arrow("api", "db", label="SQL", frame=F)
""",
        encoding="utf-8",
    )
    (diagrams_dir / "diagrams.json").write_text(
        json.dumps({"architecture": ["arch"]}, indent=2),
        encoding="utf-8",
    )


def test_excalidraw_discover_check_build_and_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    res = init_project(Registry(), name="viz", init_git=False, auto_detect_source=False)
    vault_root = res.project.vault_path
    diagrams_dir = vault_root / "_meta" / "diagrams"

    _write_sample_module(diagrams_dir, overlap=False)

    info = discover_diagrams(vault_root)
    assert info["drawings"] == {"architecture": ["arch"]}

    checked = check_diagrams(vault_root)
    assert checked["ok"]
    assert checked["results"]["architecture"]["problems"] == []

    built = build_diagrams(vault_root)
    assert built["built"][0]["path"] == "Excalidraw/architecture.excalidraw.md"

    scene = load_excalidraw_scene(vault_root / "Excalidraw" / "architecture.excalidraw.md")
    assert scene["type"] == "excalidraw"
    assert len(scene["elements"]) > 0

    # Deterministic rebuild produces identical element IDs.
    first_ids = [e["id"] for e in scene["elements"]]
    build_diagrams(vault_root)
    second_ids = [
        e["id"] for e in load_excalidraw_scene(vault_root / "Excalidraw" / "architecture.excalidraw.md")["elements"]
    ]
    assert first_ids == second_ids


def test_excalidraw_refuses_overlapping_boxes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    res = init_project(Registry(), name="viz-bad", init_git=False, auto_detect_source=False)
    vault_root = res.project.vault_path
    _write_sample_module(vault_root / "_meta" / "diagrams", overlap=True)

    checked = check_diagrams(vault_root)
    assert not checked["ok"]
    assert checked["results"]["architecture"]["problems"][0]["kind"] == "overlap"

    with pytest.raises(DuskError, match="layout problems"):
        build_diagrams(vault_root)


def test_diagram_direct_primitives() -> None:
    d = Diagram()
    d.frame("f1", 0, 0, 800, 400, "Demo")
    d.box("a", 40, 40, 200, 100, "Start", frame="f1")
    d.box("b", 340, 40, 200, 100, "Finish", frame="f1")
    d.arrow("a", "b", label="next", frame="f1")
    md = d.render_md()
    assert "# Excalidraw Data" in md
    assert "```json" in md


def _problems(d: Diagram) -> list[tuple[str, str | None, str | None]]:
    return [(p.kind, p.element, p.other) for p in check_layout(d)]


def _row(*names: str, shape: str = "rectangle") -> Diagram:
    d = Diagram()
    d.frame("f", 0, 0, 1600, 600, "Demo")
    for n, name in enumerate(names):
        d.box(name, 50 + 400 * n, 200, 200, 100, name, shape=shape, frame="f")
    return d


@pytest.mark.parametrize("frame", ["f", None])
def test_check_finds_arrows_through_boxes(frame: str | None) -> None:
    d = _row("a", "b", "c")
    d.arrow("a", "b", frame=frame)
    d.arrow("a", "c", sides="b,b", via=[(150, 400), (950, 400)], frame=frame)
    assert _problems(d) == []
    d.arrow("a", "c", frame=frame)
    assert _problems(d) == [("arrow_through_box", "a -> c", "b")]


@pytest.mark.parametrize(("shape", "hits"), [("rectangle", 1), ("ellipse", 0), ("diamond", 0)])
def test_check_knows_the_real_shape_of_a_box(shape: str, hits: int) -> None:
    d = _row("a", "b", "c", shape=shape)
    d.arrow("a", "c", sides="t,t", via=[(150, 150), (420, 250), (490, 180), (950, 150)], frame="f")  # cuts a corner
    assert [p for p in _problems(d) if p[2] == "b"] == [("arrow_through_box", "a -> c", "b")] * hits


def test_check_finds_text_and_labels_in_the_wrong_place() -> None:
    d = _row("a", "b")
    d.text(60, 210, "fits", frame="f")
    d.text(200, 260, "too long for the box", frame="f")
    d.arrow("a", "b", label="x", label_dx=180, frame="f")
    assert _problems(d) == [("text_outside_box", "too long for the box", "a"), ("label_on_box", "x", "b")]


def test_check_finds_a_table_too_narrow_for_its_types() -> None:
    tables = [{"id": "t", "fields": [{"name": "created_at", "type": "timestamp_with_time_zone_and_some_more_words"}]}]
    for width, kinds in ((460, ["text_outside_box"]), (900, [])):
        d = Diagram(sp=DEFAULT_SP, ss=DEFAULT_SS, fs=DEFAULT_FS)
        er_schema(d, 0, 0, title="T", tables=tables, table_width=width)
        assert [kind for kind, _, _ in _problems(d)] == kinds


def test_wrapped_lines_keep_only_the_indent_of_the_text() -> None:
    assert wrap("one two three", 40, 10) == "one two\nthree"
    assert wrap("  one two\nthree", 30, 10) == "  one\n  two\nthree"


def test_elements_have_the_order_keys_that_the_editor_would_add() -> None:
    d = Diagram()
    for _ in range(62 + 62 * 62 + 2):
        d.text(0, 0, "x")
    keys = [e["index"] for e in d.scene()["elements"]]
    assert [keys[n] for n in (0, 9, 10, 61, 62, 63, 3905, 3906, 3907)] == (
        ["a0", "a9", "aA", "az", "b00", "b01", "bzz", "c000", "c001"]
    )
    assert keys == sorted(keys)
    assert json.loads(d.render_md().split("```json")[1].split("```")[0])["elements"][1]["index"] == "a1"


@pytest.mark.parametrize(
    ("asked", "size", "scale", "hint"),
    [
        ({}, (1840, 821), 1.0, False),  # the frame, 10 pixels around it, and its name on top
        ({"width": 920}, (920, 411), 0.5, True),
        ({"width": 5000, "height": 401}, (900, 401), 0.489, True),
    ],
)
def test_render_shows_the_whole_drawing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, asked: dict, size: tuple[int, int], scale: float, hint: bool
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    vault_root = init_project(Registry(), name="viz", init_git=False, auto_detect_source=False).project.vault_path
    _write_sample_module(vault_root / "_meta" / "diagrams")
    commands = []

    def fake_chrome(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        (tmp_path / "out.png").write_bytes(b"png")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(runner, "find_chrome", lambda: "chrome")
    monkeypatch.setattr(runner.subprocess, "run", fake_chrome)
    result = runner.render_diagram(vault_root, "architecture", tmp_path / "out.png", **asked)
    assert (result["width"], result["height"]) == size
    assert result["scale"] == pytest.approx(scale, abs=0.001) and ("hint" in result) == hint
    assert f"--window-size={size[0]},{size[1]}" in commands[0]


def test_high_level_templates_pass_layout_checks_without_overlaps() -> None:
    d = Diagram(sp=DEFAULT_SP, ss=DEFAULT_SS, fs=DEFAULT_FS)
    y = 0.0

    _, h1 = columns_arch(
        d,
        0,
        y,
        frame_id="F_cols",
        title="SYSTEM ARCHITECTURE",
        subtitle="Left-to-right column layout with auto-sizing and foundation.",
        columns=[
            {
                "title": "CLIENTS",
                "nodes": [
                    {"id": "term", "text": "Terminal CLI\ndusk init · audit", "fill": "yellow"},
                    {"id": "agent", "text": "AI Agent\nMCP stdio client", "fill": "violet", "shape": "ellipse"},
                ],
            },
            {
                "title": "CORE",
                "nodes": [
                    {"id": "engine", "text": "Vault & Audit Engine\n10 contract rules", "fill": "green", "sw": 2},
                ],
            },
            {
                "title": "STORAGE",
                "nodes": [
                    {"id": "vault", "text": "Markdown Vault\n~/.dusk/vaults/<proj>", "fill": "grey"},
                ],
            },
        ],
        edges=[
            {"src": "term", "dst": "engine", "label": "CLI"},
            {"src": "agent", "dst": "engine", "label": "MCP"},
            {"src": "engine", "dst": "vault", "label": "atomic I/O"},
        ],
        foundation={"id": "fnd", "text": "SHARED SUBSTRATE — stdlib parser · git provenance · vault.json"},
        legend_items=[("Client", "yellow", "rectangle", False), ("Engine", "green", "rectangle", False)],
    )
    y += h1 + 200

    _, h2 = layered_arch(
        d,
        0,
        y,
        frame_id="F_layers",
        title="LAYERED ARCHITECTURE",
        subtitle="Top-to-bottom layers with cross-cutting rail.",
        layers=[
            {
                "label": "INTERFACE",
                "nodes": [
                    {"id": "l_cli", "text": "CLI", "fill": "blue"},
                    {"id": "l_mcp", "text": "MCP Server", "fill": "blue"},
                    {"id": "l_ui", "text": "Web UI", "fill": "blue"},
                ],
            },
            {
                "label": "CORE",
                "nodes": [
                    {"id": "l_vault", "text": "Vault Engine", "fill": "green"},
                    {"id": "l_audit", "text": "Drift Auditor", "fill": "green"},
                ],
            },
        ],
        edges=[
            {"src": "l_cli", "dst": "l_vault"},
            {"src": "l_mcp", "dst": "l_audit"},
        ],
        side_rail={
            "label": "REGISTRY",
            "nodes": [{"id": "l_reg", "text": "~/.dusk/registry.json", "fill": "grey"}],
        },
    )
    y += h2 + 200

    _, h3 = swimlane_flow(
        d,
        0,
        y,
        frame_id="F_flow",
        title="REFRESH WORKFLOW",
        subtitle="Commit -> audit -> refresh -> verify.",
        lanes=[
            {
                "id": "dev",
                "label": "DEVELOPER",
                "steps": [
                    {"id": "sw1", "col": 0, "text": "Commit code to main", "fill": "yellow"},
                    {"id": "sw4", "col": 3, "text": "Review doc update", "fill": "orange"},
                ],
            },
            {
                "id": "dusk",
                "label": "DUSK ENGINE",
                "steps": [
                    {"id": "sw2", "col": 1, "text": "refresh_queue() detects drift", "fill": "green"},
                    {"id": "sw3", "col": 2, "text": "Agent updates systems/ & SHA", "fill": "blue"},
                ],
            },
        ],
        edges=[
            {"src": "sw1", "dst": "sw2", "label": "post-commit"},
            {"src": "sw2", "dst": "sw3"},
            {"src": "sw3", "dst": "sw4"},
        ],
    )
    y += h3 + 200

    er_schema(
        d,
        0,
        y,
        frame_id="F_er",
        title="DATA MODEL",
        subtitle="Registry and vault entities.",
        tables=[
            {"id": "t_proj", "name": "ProjectEntry", "fill": "blue", "fields": ["PK slug: str", "vault_path: Path", "sources: dict"]},
            {"id": "t_page", "name": "Page", "fill": "green", "fields": ["PK relative_path: str", "type: str", "frontmatter: dict"]},
            {"id": "t_find", "name": "Finding", "fill": "orange", "fields": ["level: error | drift", "FK page: str", "message: str"]},
        ],
        relations=[
            {"src": "t_proj", "dst": "t_page", "label": "1:N pages"},
            {"src": "t_page", "dst": "t_find", "label": "0:N findings"},
        ],
    )

    assert check_layout(d) == []
    assert d.grown == []
    assert len(d.els) > 40


def test_template_module_builds_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    res = init_project(Registry(), name="tmpl-proj", init_git=False, auto_detect_source=False)
    vault_root = res.project.vault_path
    d_dir = vault_root / "_meta" / "diagrams"
    (d_dir / "sys_arch.py").write_text(
        """import sys
from dusk.excalidraw import columns_arch

W, H = 1800, 900

def build(d, ox, oy):
    columns_arch(
        d, ox, oy,
        frame_id="F_sys",
        title="APP ARCHITECTURE",
        columns=[
            {"title": "IN", "nodes": [{"id": "a", "text": "Client", "fill": "yellow"}]},
            {"title": "OUT", "nodes": [{"id": "b", "text": "Service", "fill": "blue"}]},
        ],
        edges=[{"src": "a", "dst": "b", "label": "HTTP"}],
        mod=sys.modules[__name__],
    )
""",
        encoding="utf-8",
    )
    (d_dir / "diagrams.json").write_text(json.dumps({"system": ["sys_arch"]}), encoding="utf-8")

    checked = check_diagrams(vault_root)
    assert checked["ok"]
    built = build_diagrams(vault_root)
    assert built["built"][0]["path"] == "Excalidraw/system.excalidraw.md"



def _sequence(messages: list[dict], blocks: list[dict] | None = None, people: str = "abc") -> Diagram:
    d = Diagram(sp=DEFAULT_SP, ss=DEFAULT_SS, fs=DEFAULT_FS)
    sequence_flow(
        d,
        0,
        0,
        frame_id="F",
        title="SEQUENCE",
        participants=[{"id": p, "text": f"Service {p}"} for p in people],
        messages=messages,
        blocks=blocks,
    )
    return d


def _contains(outer: dict, inner: dict) -> bool:
    return (
        outer["x"] < inner["x"]
        and outer["y"] < inner["y"]
        and outer["x"] + outer["width"] > inner["x"] + inner["width"]
        and outer["y"] + outer["height"] > inner["y"] + inner["height"]
    )


def test_sequence_flow_draws_messages_in_order_and_points_them_the_right_way() -> None:
    d = _sequence(
        [
            {"src": "a", "dst": "c", "label": "ask"},
            {"src": "c", "dst": "c", "label": "think"},
            {"src": "c", "dst": "a", "label": "answer", "dashed": True},
        ]
    )
    assert check_layout(d) == []
    arrows = [e for e in d.els if e["type"] == "arrow"]
    assert [e["endArrowhead"] for e in arrows] == [None] * 3 + ["arrow"] * 3  # lifelines, then messages
    ask, think, answer = arrows[3:]
    assert ask["points"][-1][0] > 0 and answer["points"][-1][0] < 0
    assert ask["points"][-1][1] == pytest.approx(0) and answer["points"][-1][1] == pytest.approx(0)
    assert think["points"][-1][0] == pytest.approx(0) and think["points"][-1][1] > 0
    assert ask["y"] < think["y"] < answer["y"]
    assert [e["strokeStyle"] for e in (ask, answer)] == ["solid", "dashed"]


def test_sequence_flow_keeps_long_labels_and_nested_blocks_apart() -> None:
    long = "a long label that has to wrap over several lines before it fits between two lifelines " * 2
    word = "POST/v1/" + "organizations/" * 5
    d = _sequence(
        [
            {"src": "a", "dst": "b", "label": long},
            {"src": "b", "dst": "b", "label": long},
            {"src": "b", "dst": "a", "label": word},
            {"src": "c", "dst": "c", "label": long},
            {"src": "a", "dst": "c"},
        ],
        blocks=[
            {"label": "inner", "start": 1, "end": 2},
            {"label": "outer", "start": 0, "end": 3},
            {"label": "innermost", "start": 1, "end": 1},
        ],
    )
    assert check_layout(d) == []
    outer, inner, innermost = (d.by_id[f"F_block{i}"] for i in range(3))
    assert _contains(outer, inner) and _contains(inner, innermost)
    assert _contains(innermost, d.by_id["lbl_F_m1"]) and _contains(outer, d.by_id["lbl_F_m3"])

    labels = [e for name, e in d.by_id.items() if name.startswith("lbl_")]
    assert len(labels) == 7
    for i, a in enumerate(labels):
        for b in labels[i + 1 :]:
            apart_x = a["x"] + a["width"] <= b["x"] or b["x"] + b["width"] <= a["x"]
            apart_y = a["y"] + a["height"] <= b["y"] or b["y"] + b["height"] <= a["y"]
            assert apart_x or apart_y
    # The long word stays between its two lifelines.
    shown = d.by_id["lbl_F_m2"]
    lines = [d.by_id[p]["x"] + d.by_id[p]["width"] / 2 for p in "ab"]
    assert lines[0] < shown["x"] and shown["x"] + shown["width"] < lines[1]


@pytest.mark.parametrize(
    ("messages", "blocks", "people", "error"),
    [
        ([{"src": "a", "dst": "typo"}], None, "ab", "message 0 has unknown dst 'typo'"),
        ([], None, "", "at least one participant"),
        ([], None, "aa", "must be unique"),
        ([{"src": "a", "dst": "b"}], [{"label": "loop", "start": 0, "end": 1}], "ab", "block 0 covers"),
        (
            [{"src": "a", "dst": "b"}] * 3,
            [{"label": "x", "start": 0, "end": 1}, {"label": "y", "start": 1, "end": 2}],
            "ab",
            "partly overlap",
        ),
    ],
)
def test_sequence_flow_explains_bad_input(messages, blocks, people, error) -> None:
    with pytest.raises(DuskError, match=error):
        _sequence(messages, blocks, people)
