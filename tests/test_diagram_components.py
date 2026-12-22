from __future__ import annotations

from pathlib import Path

import pytest

from dusk.core.vault import VaultError
from dusk.excalidraw import Diagram
from dusk.excalidraw.checker import check_layout
from dusk.excalidraw.components import build_page


@pytest.fixture
def ui(tmp_path: Path) -> Path:
    write(tmp_path, "components/button", '<style>.button{color:red}</style><button class="{{kind|main}}">{{label}}</button>')
    write(tmp_path, "components/card", "<style>.card{margin:0}</style><div>{{content}}</div>")
    return tmp_path


def write(ui: Path, source: str, text: str) -> None:
    path = ui / f"{source}.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def body(page: str) -> str:
    return page.split("<body>")[1].split("</body>")[0]


def test_components_nest_and_pass_values_on(ui: Path) -> None:
    write(ui, "components/row", '<use-component name="card"><b>{{id}}</b>'
          '<use-component name="button" label="Open {{id}}" kind=\'plain\'/></use-component>')
    write(ui, "screens/orders", '<!-- <use-component name="gone"> --><h1>Orders</h1>'
          '<use-component name="row" id="1"></use-component><use-component name="row" id="2"></use-component>')
    assert body(build_page(ui, "screens/orders")) == (
        '<h1>Orders</h1><div><b>1</b><button class="plain">Open 1</button></div>'
        '<div><b>2</b><button class="plain">Open 2</button></div>'
    )


def test_styles_are_added_once_and_the_outer_page_comes_last(ui: Path) -> None:
    (ui / "tokens.css").write_text(":root{--brand:blue}", encoding="utf-8")
    write(ui, "screens/two", '<style>.button{color:green}</style><use-component name="card">'
          '<use-component name="button" label="A"/><use-component name="button" label="B"/></use-component>')
    page = build_page(ui, "screens/two")
    assert page.count(".button{color:red}") == 1
    order = [page.index(css) for css in ("--brand:blue", ".button{color:red}", ".card{margin:0}", ".button{color:green}")]
    assert order == sorted(order)
    assert "<style" not in body(page)


def test_values_are_escaped_once(ui: Path) -> None:
    write(ui, "components/save", '<use-component name="button" label="{{label}}"/>')
    page = build_page(ui, "components/save", {"label": 'A & B <script>"x"</script>'})
    assert "A &amp; B &lt;script&gt;&quot;x&quot;&lt;/script&gt;</button>" in page


@pytest.mark.parametrize(
    ("screen", "message"),
    [
        ('<use-component name="buton" label="A"/>', r"screens/bad uses components/buton.*found: button, card"),
        ('<use-component name="button"/>', "needs a value for label"),
        ('<use-component name="button" label="A" colour="red"/>', "no placeholder for colour"),
        ('<use-component name="button" label="A">text</use-component>', "no {{content}} placeholder"),
        ('<use-component name="card" content="A"/>', "no placeholder for content"),
        ('<use-component name="button" label=A />', "not written as"),
        ('<use-component label="A"/>', "without a valid name"),
        ('<use-component name="button" name="A"/>', "name twice; name picks the component"),
        ('<use-component name="../../secret"/>', "without a valid name"),
        ('<use-component name="card">', "never closed"),
        ("</use-component>", "without an opening tag"),
        ("<script>alert(1)</script>", "scripts do not run"),
        ('<img alt="logo" src="logo.png">', "loads another file"),
        ('<div style="background:url(https://example.com/a.png)"></div>', "loads another file"),
    ],
)
def test_mistakes_are_reported(ui: Path, screen: str, message: str) -> None:
    write(ui, "screens/bad", screen)
    with pytest.raises(VaultError, match=message):
        build_page(ui, "screens/bad")


def test_an_id_goes_on_the_first_tag_unless_the_component_uses_it(ui: Path) -> None:
    write(ui, "components/row", "<p>{{id}}</p>")
    write(ui, "components/plain", "text")
    write(ui, "screens/ids", '<use-component name="button" id="save" label="A"/><use-component name="row" id="7"/>')
    assert body(build_page(ui, "screens/ids")) == '<button id="save" class="main">A</button><p>7</p>'
    write(ui, "screens/none", '<use-component name="plain" id="x"/>')
    with pytest.raises(VaultError, match="no tag to put the id"):
        build_page(ui, "screens/none")


def test_a_component_cannot_use_itself(ui: Path) -> None:
    write(ui, "components/a", '<use-component name="b"/>')
    write(ui, "components/b", '<use-component name="a"/>')
    with pytest.raises(VaultError, match="a -> b -> a"):
        build_page(ui, "components/a")


@pytest.mark.parametrize("source", ["orders", "screens/../../x", "/etc/passwd", "screens/a.html"])
def test_only_the_ui_folder_can_be_read(ui: Path, source: str) -> None:
    with pytest.raises(VaultError, match="unknown UI source"):
        build_page(ui, source)


def test_every_page_blocks_scripts_and_allows_inline_images(ui: Path) -> None:
    write(ui, "screens/pic", '<img alt="" src="data:image/png;base64,AA"><svg><rect fill="url(#g)"/></svg><p>src = x</p>')
    head = build_page(ui, "screens/pic").split("<style>")[0]
    assert "default-src 'none'" in head
    assert "script-src" not in head


def test_live_html_keeps_css_pixels_takes_arrows_and_is_checked(ui: Path) -> None:
    d = Diagram(sp=1.3, ss=1.12, fs=1.6, ui_dir=ui)
    d.frame("F", 0, 0, 1000, 500, "F")
    first = d.html("one", 50, 50, 390, 200, "components/button", {"label": "A"}, frame="F")
    d.html("two", 500, 50, 390, 200, "components/button", {"label": "B"}, frame="F")
    arrow = d.arrow("one", "two", frame="F")
    assert (first["x"], first["width"]) == (65, 390)
    assert arrow["startBinding"]["elementId"] == first["id"]
    assert check_layout(d) == []

    d.html("over", 100, 100, 390, 200, "components/button", {"label": "C"}, frame="F")
    d.html("out", 800, 300, 390, 200, "components/button", {"label": "D"}, frame="F")
    assert [(p.kind, p.element, p.other) for p in check_layout(d)] == [
        ("overlap", "one", "over"),
        ("outside_frame", "out", "F"),
        ("arrow_through_box", "one -> two", "over"),
    ]


def test_live_html_needs_a_ui_folder() -> None:
    with pytest.raises(VaultError, match="ui_dir"):
        Diagram().html("a", 0, 0, 10, 10, "screens/a")
