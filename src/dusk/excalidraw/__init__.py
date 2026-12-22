"""Programmatic Excalidraw diagram library, reusable templates, validator, builder, and renderer."""

from dusk.excalidraw.exlib import FILL, STROKE, Diagram, line_w, text_size, wrap
from dusk.excalidraw.templates import (
    columns_arch,
    er_schema,
    layered_arch,
    swimlane_flow,
)
from dusk.excalidraw.templates.helpers.cards import KIND as CARD_KIND, card, cards_frame, step
from dusk.excalidraw.templates.helpers.legend import DEFAULT_LEGEND, legend
from dusk.excalidraw.templates.helpers.ui import C as UI_COLORS, UI, end_frame, section, start_frame

__all__ = [
    "CARD_KIND",
    "DEFAULT_LEGEND",
    "Diagram",
    "FILL",
    "STROKE",
    "UI",
    "UI_COLORS",
    "card",
    "cards_frame",
    "columns_arch",
    "end_frame",
    "er_schema",
    "layered_arch",
    "legend",
    "line_w",
    "section",
    "start_frame",
    "step",
    "swimlane_flow",
    "text_size",
    "wrap",
]
