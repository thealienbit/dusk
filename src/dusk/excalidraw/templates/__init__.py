"""Reusable Excalidraw diagram templates with automatic layout.

These keep all coordinate math, spacing, box sizing, frame sizing and legend placement inside
Dusk, so a vault's diagram modules only declare their nodes and edges.

Modules, lowest first. `helpers` and `layouts` do not import from each other:
    building_blocks.py  what the layouts share: box sizing, header, arrows, legend row and frame
    routing.py          paths for arrows that go around boxes, used by some layouts
    helpers/            a legend row, for frames drawn by hand
    layouts/            the ready-made layouts, one module each
"""

from dusk.excalidraw.templates.helpers.legend import legend as draw_legend
from dusk.excalidraw.templates.layouts import (
    columns_arch,
    decision_tree,
    deployment_map,
    er_schema,
    layered_arch,
    sequence_flow,
    state_machine,
    swimlane_flow,
    timeline,
    ui_screens,
)

__all__ = [
    "columns_arch",
    "decision_tree",
    "deployment_map",
    "draw_legend",
    "er_schema",
    "layered_arch",
    "sequence_flow",
    "state_machine",
    "swimlane_flow",
    "timeline",
    "ui_screens",
]
