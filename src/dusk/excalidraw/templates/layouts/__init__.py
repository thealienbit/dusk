"""Ready-made layouts, one module each. They place, size and space everything from a description.

    columns.py     left to right columns, such as clients, interfaces, core, storage
    layered.py     layers from top to bottom, with an optional side rail
    swimlane.py    steps over time, with one lane per person or service
    er.py          tables or entities, and their relations
    sequence.py    messages between people or services, in order
    decision.py    questions that branch until each path reaches an outcome
    state.py       the states something can be in, and what moves it between them
    deployment.py  where things run: nodes inside zones, and what talks to what
    timeline.py    bars and milestones on a shared time axis
    screens.py     an app's screens, shown live, and how a user moves between them

To add one: write its module, export it here and in `templates`, and describe it in `guide.py`.
"""

from dusk.excalidraw.templates.layouts.columns import columns_arch
from dusk.excalidraw.templates.layouts.decision import decision_tree
from dusk.excalidraw.templates.layouts.deployment import deployment_map
from dusk.excalidraw.templates.layouts.er import er_schema
from dusk.excalidraw.templates.layouts.layered import layered_arch
from dusk.excalidraw.templates.layouts.screens import ui_screens
from dusk.excalidraw.templates.layouts.sequence import sequence_flow
from dusk.excalidraw.templates.layouts.state import state_machine
from dusk.excalidraw.templates.layouts.swimlane import swimlane_flow
from dusk.excalidraw.templates.layouts.timeline import timeline

__all__ = [
    "columns_arch",
    "decision_tree",
    "deployment_map",
    "er_schema",
    "layered_arch",
    "sequence_flow",
    "state_machine",
    "swimlane_flow",
    "timeline",
    "ui_screens",
]
