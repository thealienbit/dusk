"""Authoring guide for Excalidraw frame modules, served to agents by the `diagram_guide` tool.

Layout signatures, colors and shapes are read from the library itself so they cannot drift
from the code; the examples are built by the test suite.
"""

from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

from dusk.excalidraw import templates
from dusk.excalidraw.exlib import FILL, STROKE, Diagram
from dusk.excalidraw.runner import diagram_paths

GUIDE_HINT = "Call diagram_guide for the module format, ready-made layouts and a working example."

EXAMPLE_MODULE = '''\
"""Order flow, drawn with the swimlane layout."""

from dusk.excalidraw import swimlane_flow


def build(d, ox, oy):
    return swimlane_flow(
        d, ox, oy,
        frame_id="F_order",
        frame_name="1 · Order flow",
        title="ORDER FLOW",
        subtitle="From checkout to the stored order.",
        lanes=[
            {"label": "CUSTOMER", "steps": [
                {"id": "order_checkout", "col": 0, "text": "Checks out", "fill": "yellow"},
            ]},
            {"label": "API", "steps": [
                {"id": "order_validate", "col": 1, "text": "Validates\\nthe order", "fill": "blue"},
                {"id": "order_store", "col": 2, "text": "Stores it", "fill": "green"},
            ]},
        ],
        edges=[
            {"src": "order_checkout", "dst": "order_validate", "label": "POST"},
            {"src": "order_validate", "dst": "order_store", "label": "valid"},
        ],
        legend_items=[("Customer", "yellow", "rectangle", False), ("API", "blue", "rectangle", False)],
    )
'''

EXAMPLE_PRIMITIVES = '''\
W, H = 900, 400


def build(d, ox, oy):
    d.frame("F_free", ox, oy, W, H, "Free layout")
    d.box("free_a", ox + 60, oy + 120, 260, 120, "Service A", fill="blue", frame="F_free")
    d.box("free_b", ox + 520, oy + 120, 260, 120, "Service B", fill="green", frame="F_free")
    d.arrow("free_a", "free_b", label="calls", frame="F_free")
    return W, H
'''

EXAMPLE_UI = {
    "ui/tokens.css": """\
:root { --brand: #4f46e5; --ink: #1f2937; --line: #e5e7eb; --radius: 8px; }
body { font: 16px/1.4 system-ui; color: var(--ink); }
""",
    "ui/components/button.html": """\
<style>
.button { border: 0; border-radius: var(--radius); padding: 10px 18px; font: 600 15px system-ui; }
.button-primary { background: var(--brand); color: #fff; }
.button-plain { background: #fff; color: var(--ink); border: 1px solid var(--line); }
</style>
<button class="button button-{{kind|primary}}">{{label}}</button>
""",
    "ui/components/card.html": """\
<style>.card { padding: 16px; border: 1px solid var(--line); border-radius: var(--radius); }</style>
<div class="card"><h3>{{title}}</h3>{{content}}</div>
""",
    "ui/screens/orders.html": """\
<style>.orders { padding: 24px; }</style>
<main class="orders">
  <use-component name="card" title="Order 1001">
    <p>Waiting for payment</p>
    <use-component name="button" id="open" label="Open" kind="plain"></use-component>
  </use-component>
</main>
""",
    "ui/screens/order.html": """\
<style>.order { padding: 24px; }</style>
<main class="order">
  <h2>Order 1001</h2>
  <use-component name="button" id="pay" label="Pay now"></use-component>
</main>
""",
    "orders_flow.py": """\
from dusk.excalidraw import ui_screens


def build(d, ox, oy):
    return ui_screens(
        d, ox, oy,
        frame_id="F_orders_flow",
        frame_name="Orders on a phone",
        title="ORDERS",
        device="phone",
        screens=[{"id": "orders", "label": "Orders"}, {"id": "order", "label": "One order"}],
        flows=[
            {"src": "orders", "from": "open", "dst": "order", "label": "Tap"},
            {"src": "order", "from": "pay", "dst": "orders", "label": "Paid"},
        ],
    )
""",
    "orders_ui.py": """\
W, H = 900, 480


def build(d, ox, oy):
    d.frame("F_orders", ox, oy, W, H, "Orders")
    d.html("ui_button", ox + 60, oy + 80, 160, 60, "components/button", {"label": "New order"}, frame="F_orders")
    d.html("ui_orders", ox + 300, oy + 80, 520, 340, "screens/orders", frame="F_orders")
    return W, H
""",
}

_LAYOUTS: dict[str, dict[str, str]] = {
    "columns_arch": {
        "use_for": "Architecture read left to right, such as clients, interfaces, core, storage.",
        "content": 'columns=[{"title": str, "nodes": [node, ...]}]; '
        'foundation={"id": str, "text": str, "fill": color} draws a full-width bar underneath',
    },
    "layered_arch": {
        "use_for": "Layers stacked top to bottom, with an optional side rail for shared concerns.",
        "content": 'layers=[{"label": str, "nodes": [node, ...]}]; '
        'side_rail={"label": str, "nodes": [node, ...]}',
    },
    "swimlane_flow": {
        "use_for": "A process that moves between people or services over time.",
        "content": 'lanes=[{"label": str, "steps": [node + {"col": int}, ...]}]; '
        "col is the time step, shared by all lanes",
    },
    "er_schema": {
        "use_for": "Database tables or entities and how they relate.",
        "content": 'tables=[{"id": str, "name": str, "fields": [{"name": str, "type": str, "key": "PK" | "FK"}, ...], '
        '"fill": color, "row": int, "col": int}], where a field can also be plain text; relations takes a list of '
        'edges, without sides. Join fields with {"src": "orders.user_id", "dst": "users.id"}, or tables with their ids. '
        '"type": "many-to-one" | "one-to-many" | "one-to-one" | "many-to-many", read from src to dst, draws the ends '
        "as in a database diagram; without it the relation is an arrow. Relations to the same field join into one "
        "line. Put related tables in neighbouring cells. Split more than about 25 tables into several frames, one per "
        "area: large frames are hard to read and slow to build",
    },
    "sequence_flow": {
        "use_for": "Messages between people or services in the order they happen, such as an API call.",
        "content": 'participants=[node, ...]; messages=[{"src": id, "dst": id, "label": str, "dashed": bool, '
        '"color": stroke}] in order, dashed for a reply, same src and dst for a self-call; '
        'blocks=[{"label": "loop: until paid", "start": int, "end": int}] outlines messages start to end, '
        "counted from 0. Draw an if/else as two blocks, one after the other",
    },
    "decision_tree": {
        "use_for": "Questions that lead to different outcomes, such as which plan or fix applies.",
        "content": 'root=node + {"answers": [{"label": "yes", "to": node}, ...]}, nested as deep as needed; '
        "a node with answers is a question, one without is an outcome",
    },
    "state_machine": {
        "use_for": "The states something can be in, such as an order, and what moves it between them.",
        "content": 'states=[node + {"row": int, "col": int, "kind": "start" | "normal" | "end"}]; start and end '
        "are drawn as dots, and their text is optional; transitions takes a list of edges, without sides. "
        "Put states that follow each other in neighbouring cells",
    },
    "deployment_map": {
        "use_for": "Where things run, such as clouds, networks and servers, and what talks to what.",
        "content": 'zones=[{"label": str, "nodes": [node, ...], "zones": [zone, ...], "color": stroke, '
        '"direction": "row" | "column"}], nested as deep as needed; leave out label for no outline, such as for '
        "users outside; edges join nodes, not zones, without sides",
    },
    "timeline": {
        "use_for": "What happens when, such as a roadmap or project plan.",
        "content": 'periods=["Jan", "Feb", ...]; lanes=[{"label": str, "items": [{"text": str, "start": number, '
        '"end": number, "fill": color}]}]; milestones=[{"at": number, "text": str, "color": stroke}]. Time counts '
        "periods from 0: start 0, end 2 fills the first two, and 2.5 is halfway through the third",
    },
    "ui_screens": {
        "use_for": "An app's screens side by side, shown live, and how a user moves between them. See ui_design.",
        "content": 'screens=[{"id": str, "source": "screens/<name>", "values": {}, "label": str, "device": "phone" | '
        '"tablet" | "browser", "url": str, "row": int, "col": int, "w": int, "h": int}]; source defaults to '
        "screens/<id>, and w and h to the size of the device in CSS pixels; "
        'flows=[{"src": screen id, "from": element id, "dst": screen id, "label": str, "color": stroke, '
        '"dashed": bool}]. With from, the arrow starts level with that element, and both get the same number',
    },
}


def _signature(func: Any, *, method: bool = False) -> str:
    sig = inspect.signature(func)
    params = [
        p.replace(annotation=inspect.Parameter.empty)
        for name, p in sig.parameters.items()
        if not (method and name == "self") and name != "mod"
    ]
    return f"{func.__name__}{sig.replace(parameters=params, return_annotation=inspect.Signature.empty)}"


def diagram_guide(vault_root: Path | None = None) -> dict[str, Any]:
    """Return how to write, check and build a diagram; paths follow the vault's config if given."""
    if vault_root is None:
        paths = {"modules": "_meta/diagrams", "manifest": "_meta/diagrams/diagrams.json", "output": "Excalidraw"}
    else:
        modules, output, manifest = diagram_paths(vault_root)
        paths = {"modules": str(modules), "manifest": str(manifest), "output": str(output)}

    return {
        "overview": "A drawing is one or more frames stacked vertically. Each frame is a Python module "
        "you write; Dusk checks the layout and generates the .excalidraw.md file.",
        "paths": paths,
        "steps": [
            f"Write {paths['modules']}/<module>.py with a build(d, ox, oy) function. Use your normal file "
            "tools: this folder is the exception to editing the vault through `create` and `update`.",
            f'Add the drawing to {paths["manifest"]}, listing its frames in order: '
            '{"<drawing>": ["<module>", ...]}. Keep the entries already there.',
            'Run diagram_check(name="<drawing>") and fix every problem it lists; check_problems explains them.',
            'Run diagram_render(target="<drawing>") and look at the PNG at output_path. It shows the whole drawing. '
            "The check cannot tell whether arrows are easy to follow. If text is too small, render one module.",
            'Run diagram_build(name="<drawing>"). It refuses to write while layout problems remain.',
        ],
        "check_problems": {
            "overlap": "Two boxes overlap or nearly touch. Move them apart.",
            "outside_frame": "Something sticks out of its frame. Make the frame larger, or move it inside.",
            "text_outside_box": "Text is wider or taller than its box. Shorten it, or use a wider box, such as "
            "table_width in er_schema.",
            "arrow_through_box": "An arrow crosses a box. Move the boxes, or give the edge other sides or a via.",
            "label_on_box": "An arrow's label covers a box. Shorten the label, or leave more space between the boxes.",
            "grown": "Not a problem, and listed separately: these boxes were made taller to fit their text. Check "
            "that they still line up with their neighbours.",
        },
        "rules": [
            "Do not edit the generated .excalidraw.md: the next build overwrites it.",
            "Prefer a layout over placing boxes by hand; layouts size and space everything.",
            "Return the layout's result from build() so the next frame is placed below it. With hand-placed "
            "boxes, return (width, height).",
            "Box ids and frame ids must be unique across every frame in a drawing.",
            "columns_arch, layered_arch and swimlane_flow silently skip an edge whose src or dst is not a "
            "known box id. The other layouts report it as an error.",
            "layered_arch draws straight arrows, which can cross boxes. Connect boxes in neighbouring layers, or use "
            "columns_arch, where arrows go around the boxes.",
            "Hand-placed boxes need ox and oy added to their position, and frame=<frame id>.",
        ],
        "layouts": {
            name: {**info, "signature": _signature(getattr(templates, name))} for name, info in _LAYOUTS.items()
        },
        "shared_shapes": {
            "node": '{"id": str, "text": str, "fill": color, "shape": shape, "dashed": bool, "sw": line width}; '
            "only id and text are needed",
            "edge": '{"src": id, "dst": id, "label": str, "dashed": bool, "color": stroke, "sides": "r,l", '
            '"label_at": 0.0-1.0}; only src and dst are needed. sides are the exit and entry edges: l, r, t, b. '
            "In columns_arch and swimlane_flow, arrows go around the boxes and labels find their own place, so "
            "leave out label_at, and give sides only to force them. Those two and layered_arch also take "
            '"head": None | "arrow" and "tail": None | "arrow" for the arrowheads at dst and src, and '
            '"via": [(x, y), ...] for a path of your own: its corners, placed like boxes, with ox and oy added',
            "legend_items": "[(label, color, shape, dashed), ...]",
        },
        "primitives": {
            name: _signature(getattr(Diagram, name), method=True) for name in ("frame", "box", "text", "arrow", "html")
        },
        "ui_design": {
            "use_for": "Designing an app's screens and components in HTML and CSS. The drawing shows them live: "
            "sharp at any zoom, with CSS animations.",
            "files": {
                f"{paths['modules']}/ui/tokens.css": "The project's colors, fonts and spacing, as CSS variables",
                f"{paths['modules']}/ui/components/<name>.html": "One component: its HTML, and its CSS in <style>",
                f"{paths['modules']}/ui/screens/<name>.html": "One screen, built from components",
            },
            "steps": [
                "Read the components that exist, and reuse them before writing a new one.",
                "Set the look in tokens.css, then write each missing component.",
                "Write the screen from components, and only add the HTML and CSS that places them.",
                "Show screens with the ui_screens layout. It draws the devices and the arrows between screens.",
                'To show one component, or a sheet of them, place each with d.html(..., "components/<name>", values).',
                "Then check, render and build the drawing as usual.",
            ],
            "syntax": {
                '<use-component name="button" label="Save"></use-component>': "Inserts a component. The other "
                "attributes fill its placeholders. Components can use components",
                "{{label}}": "A placeholder that must be given a value",
                "{{kind|primary}}": "A placeholder with a default. {{kind|}} is empty by default",
                "{{content}}": "Where the HTML between the <use-component> tags goes",
                'id="save"': "On a <use-component>, goes on the component's first tag. Use it as `from` in ui_screens",
            },
            "rules": [
                "HTML and CSS only. Scripts do not run, and nothing loads from other files or the internet: use "
                "inline SVG or data: URLs for images.",
                "A placeholder cannot be called name, because that attribute picks the component.",
                "Start class names with the component's name. All the CSS of a page is shared.",
                "w and h of d.html are CSS pixels, so use the real size of the device, such as 390 x 844 for a phone. "
                "Positions and frames are larger: 100 of them take 130 pixels.",
                "Content taller than h is cut off in the PNG, and diagram_check cannot see that. Look at the PNG.",
                "Nothing can be drawn on top of a live screen, so keep labels and arrows beside it.",
                "Rebuild the drawing after changing a component: the drawing keeps a copy of the HTML.",
            ],
            "example_files": EXAMPLE_UI,
        },
        "colors": list(FILL),
        "strokes": list(STROKE),
        "shapes": ["rectangle", "ellipse", "diamond"],
        "example_module": EXAMPLE_MODULE,
        "example_primitives": EXAMPLE_PRIMITIVES,
    }
