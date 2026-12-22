"""The ui_screens layout: devices, live pages, and arrows that start level with a button."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import pytest

from dusk.core.vault import VaultError
from dusk.excalidraw import ui_screens
from dusk.excalidraw.checker import DEFAULT_FS, DEFAULT_SP, DEFAULT_SS, check_layout
from dusk.excalidraw.chrome import PageQuery, find_chrome, measure
from dusk.excalidraw.exlib import Diagram
from dusk.excalidraw.templates.layouts import screens
from dusk.excalidraw.templates.layouts.screens import BAR, EDGE
from test_diagram_layouts import arrows, labels, overlap, passes_through

PHONE = {"device": "phone"}


@pytest.fixture
def spots(monkeypatch: pytest.MonkeyPatch) -> dict[str, tuple[float, float, float, float]]:
    """Where each element is, instead of asking Chrome."""
    found = {"top": (20, 100, 80, 40), "left": (20, 700, 80, 40), "right": (290, 700, 80, 40)}
    monkeypatch.setattr(screens, "measure", lambda queries: [{i: found.get(i) for i in q.ids} for q in queries])
    return found


def draw(tmp_path: Path, shown: list[dict[str, Any]], flows: list[dict[str, Any]], **options: Any) -> Diagram:
    (tmp_path / "screens").mkdir(exist_ok=True)
    (tmp_path / "screens/page.html").write_text("<h1>Page</h1>", encoding="utf-8")
    d = Diagram(sp=DEFAULT_SP, ss=DEFAULT_SS, fs=DEFAULT_FS, ui_dir=tmp_path)
    ui_screens(d, 0, 0, title="T", screens=[{"source": "screens/page", **s} for s in shown], flows=flows, **options)
    return d


def test_devices_hold_a_page_of_their_real_size(tmp_path: Path) -> None:
    shown = [{"id": "web", "url": "a.example"}, {"id": "pad", "device": "tablet"}, {"id": "tel", "device": "phone", "h": 600}]
    d = draw(tmp_path, shown, [])
    assert check_layout(d) == []
    sizes = {i: (d.by_id[f"{i}_page"]["width"], d.by_id[f"{i}_page"]["height"]) for i in ("web", "pad", "tel")}
    assert sizes == {"web": (1280, 800), "pad": (820, 1180), "tel": (390, 600)}
    web, page = d.by_id["web"], d.by_id["web_page"]
    assert (page["x"] - web["x"], page["y"] - web["y"]) == (EDGE, BAR)
    assert web["groupIds"] == page["groupIds"] != d.by_id["pad"]["groupIds"]


def test_arrow_starts_level_with_its_button_and_shares_its_number(tmp_path: Path, spots: Any) -> None:
    flows = [
        {"src": "a", "from": "right", "dst": "b", "label": "Tap"},
        {"src": "a", "from": "right", "dst": "c"},
        {"src": "b", "from": "top", "dst": "a"},
        {"src": "b", "dst": "c", "label": "Later"},
    ]
    d = draw(tmp_path, [{"id": i} for i in "abc"], flows, **PHONE)
    starts = [path[0][1] for path in arrows(d)]
    for start, screen, button in ((starts[0], "a", "right"), (starts[2], "b", "top")):
        _, y, _, h = spots[button]
        assert abs(start - (d.by_id[f"{screen}_page"]["y"] + y + h / 2)) < 10
    assert 9 <= abs(starts[0] - starts[1]) <= 28, "two arrows from one button leave next to each other"
    page = d.by_id["a_page"]["customData"]["generationData"]["html"]
    assert page.count("z-index:2147483647") == 1
    assert ">1</div></body></html>" in page
    assert ">2</div></body></html>" in d.by_id["b_page"]["customData"]["generationData"]["html"]
    texts = [e["text"] for e in d.els if e["type"] == "text"]
    assert [t for t in texts if t in ("1 · Tap", "1", "2", "Later")] == ["1 · Tap", "1", "2", "Later"]


@pytest.mark.parametrize("seed", range(12))
def test_arrows_go_around_screens_and_do_not_touch(tmp_path: Path, spots: Any, seed: int) -> None:
    r = random.Random(seed)
    ids = [f"s{n}" for n in range(r.randint(2, 6))]
    flows = [
        {"src": r.choice(ids), "dst": r.choice(ids), "from": r.choice([None, *spots]), "label": r.choice(["", "Tap"])}
        for _ in range(r.randint(1, 6))
    ]
    d = draw(tmp_path, [{"id": i, "device": r.choice(["phone", "tablet"])} for i in ids], flows, cols=3)
    assert check_layout(d) == []
    boxes = [d.by_id[i] for i in ids]
    for path in arrows(d):
        assert not any(passes_through(path, box) for box in boxes)
    for label in labels(d):
        assert not any(overlap(label, box) for box in boxes)


@pytest.mark.parametrize(
    ("shown", "flows", "message"),
    [
        ([], [], "at least one screen"),
        ([{"id": "a"}, {"id": "a"}], [], "used twice"),
        ([{"id": "a", "col": 1}, {"id": "b"}], [], "row 0, col 1"),
        ([{"id": "a", "device": "watch"}], [], "use one of"),
        ([{"id": "a", "source": "screens/gone"}], [], "does not exist"),
        ([{"id": "a"}], [{"src": "a", "dst": "z"}], "unknown dst"),
        ([{"id": "a"}], [{"src": "a", "from": "gone", "dst": "a"}], 'no element with id="gone"'),
        ([{"id": "a", "h": 300}], [{"src": "a", "from": "left", "dst": "a"}], "outside the visible"),
    ],
)
def test_mistakes_are_reported(tmp_path: Path, spots: Any, shown: Any, flows: Any, message: str) -> None:
    with pytest.raises(VaultError, match=message):
        draw(tmp_path, shown, flows, **PHONE)


def test_without_chrome_only_from_is_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("dusk.excalidraw.chrome.find_chrome", lambda: None)
    measure.cache_clear()
    draw(tmp_path, [{"id": "a"}, {"id": "b"}], [{"src": "a", "dst": "b"}])
    with pytest.raises(VaultError, match="needs Google Chrome"):
        draw(tmp_path, [{"id": "a"}, {"id": "b"}], [{"src": "a", "from": "x", "dst": "b"}])


@pytest.mark.skipif(find_chrome() is None, reason="needs Chrome")
def test_chrome_measures_elements_after_their_animation() -> None:
    page = (
        "<!doctype html><style>body{margin:0}@keyframes in{from{transform:translateX(900px)}}"
        "#b{position:absolute;right:10px;top:50%;width:100px;height:40px;animation:in 60s}</style><div id=b></div>"
    )
    small, large = measure((PageQuery(page, 390, 800, ("b", "gone")), PageQuery(page, 1280, 600, ("b",))))
    assert small == {"b": (280, 400, 100, 40), "gone": None}
    assert large == {"b": (1170, 300, 100, 40)}
