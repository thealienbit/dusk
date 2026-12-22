"""Ready-made layouts, one module each. They place, size and space everything from a description.

    columns.py     left to right columns, such as clients, interfaces, core, storage
    layered.py     layers from top to bottom, with an optional side rail
    swimlane.py    steps over time, with one lane per person or service
    er.py          tables or entities, and their relations

To add one: write its module, export it here and in `templates`, and describe it in `guide.py`.
"""

from dusk.excalidraw.templates.layouts.columns import columns_arch
from dusk.excalidraw.templates.layouts.er import er_schema
from dusk.excalidraw.templates.layouts.layered import layered_arch
from dusk.excalidraw.templates.layouts.swimlane import swimlane_flow

__all__ = [
    "columns_arch",
    "er_schema",
    "layered_arch",
    "swimlane_flow",
]
