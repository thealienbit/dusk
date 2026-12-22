"""Programmatic Excalidraw diagram library, reusable templates, validator, builder, and renderer."""

from dusk.excalidraw.exlib import FILL, STROKE, Diagram, line_w, text_size, wrap
from dusk.excalidraw.templates import (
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
from dusk.excalidraw.templates.helpers.legend import DEFAULT_LEGEND, legend

__all__ = [
    "DEFAULT_LEGEND",
    "Diagram",
    "FILL",
    "STROKE",
    "columns_arch",
    "decision_tree",
    "deployment_map",
    "er_schema",
    "layered_arch",
    "legend",
    "line_w",
    "sequence_flow",
    "state_machine",
    "swimlane_flow",
    "text_size",
    "timeline",
    "ui_screens",
    "wrap",
]
