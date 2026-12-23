from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from dusk.common.errors import DuskError
from dusk.excalidraw import templates
from dusk.excalidraw.guide import EXAMPLE_MODULE, EXAMPLE_PRIMITIVES
from dusk.excalidraw.reader import load_excalidraw_scene
from dusk.excalidraw.templates.layouts import screens
from dusk.mcp.server import DuskSession, build_server
from dusk.registry import Registry
from dusk.scaffold import init_project


@pytest.fixture
def session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> DuskSession:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    registry = Registry()
    init_project(registry, name="viz", init_git=False, auto_detect_source=False)
    return DuskSession(registry)


def test_guide_works_without_a_project_and_covers_every_layout(session: DuskSession) -> None:
    guide = session.diagram_guide()
    assert "project" not in guide
    layouts = {n for n in templates.__all__ if n != "draw_legend"}
    assert set(guide["layouts"]) == layouts
    assert "lanes" in guide["layouts"]["swimlane_flow"]["signature"]
    json.dumps(guide)


def test_following_the_guide_builds_its_examples(session: DuskSession) -> None:
    session.select_project(project="viz")
    guide = session.diagram_guide()
    modules = Path(guide["paths"]["modules"])
    (modules / "order.py").write_text(guide["example_module"], encoding="utf-8")
    (modules / "free.py").write_text(guide["example_primitives"], encoding="utf-8")
    Path(guide["paths"]["manifest"]).write_text(json.dumps({"flow": ["order", "free"]}), encoding="utf-8")

    checked = session.diagram_check(name="flow")
    assert checked["ok"], checked
    assert "hint" not in checked
    assert "hint" not in session.diagram_list()
    session.diagram_build(name="flow")
    built = Path(guide["paths"]["output"]) / "flow.excalidraw.md"
    assert "Stores it" in built.read_text(encoding="utf-8")


def test_following_the_guide_builds_its_ui_example(session: DuskSession, monkeypatch: pytest.MonkeyPatch) -> None:
    session.select_project(project="viz")
    guide = session.diagram_guide()
    modules = Path(guide["paths"]["modules"])
    for name, text in guide["ui_design"]["example_files"].items():
        (modules / name).parent.mkdir(parents=True, exist_ok=True)
        (modules / name).write_text(text, encoding="utf-8")

    # Stands in for Chrome, which measures where the buttons are.
    monkeypatch.setattr(screens, "measure", lambda queries: [{i: (20, 100, 80, 40) for i in q.ids} for q in queries])
    checked = session.diagram_check()
    assert checked["ok"], checked
    assert set(checked["results"]) == {"orders_flow", "orders_ui"}
    session.diagram_build()
    scene = load_excalidraw_scene(Path(guide["paths"]["output"]) / "orders_ui.excalidraw.md")
    button, orders = (e["customData"]["generationData"]["html"] for e in scene["elements"] if e["type"] == "iframe")
    assert '<button class="button button-primary">New order</button>' in button
    assert '<button id="open" class="button button-plain">Open</button>' in orders


def test_example_edges_all_point_at_real_boxes() -> None:
    # Layouts skip unknown ids silently, so a typo in the example would not fail the build.
    from dusk.excalidraw.exlib import Diagram

    for source, arrows in ((EXAMPLE_MODULE, 2), (EXAMPLE_PRIMITIVES, 1)):
        scope: dict = {}
        exec(source, scope)  # noqa: S102
        d = Diagram()
        scope["build"](d, 0, 0)
        assert sum(e["type"] == "arrow" for e in d.els) == arrows


def test_empty_project_points_to_the_guide(session: DuskSession) -> None:
    session.select_project(project="viz")
    assert "diagram_guide" in session.diagram_list()["hint"]
    assert "diagram_guide" in session.diagram_check()["hint"]
    with pytest.raises(DuskError, match="diagram_guide"):
        session.diagram_build()


def test_guide_is_registered_as_a_tool(session: DuskSession) -> None:
    tools = {t.name for t in asyncio.run(build_server(session).list_tools())}
    assert "diagram_guide" in tools
