"""The parts a feature can add to the guide."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum


class Step(Enum):
    """The steps of working with the user, in order. The value is what every step starts with."""

    UNDERSTAND = "Understand. Read the code before proposing anything: it shows what is true today."
    DISCUSS = "Discuss. Break a complex system into parts, and recommend an option with its trade-offs."
    RECORD = "Record, once you and the user agree on the design. Their agreement covers this step."
    BUILD = "Build one task at a time. If the design turns out to be wrong, tell the user."
    SHOW = "Show. When a change is ready, try it yourself, then say what to open and what to test."
    FINISH = "Finish, when the user is satisfied."


@dataclass(frozen=True)
class Feature:
    title: str
    summary: str  # one line, for the MCP instructions
    guide: str  # what it is, why it exists and how to use it, for the full guide
    tools: tuple[str, ...] = ()  # its MCP tools; the guide must mention each one
    steps: Mapping[Step, str] = field(default_factory=dict)  # when to use it
    limits: tuple[str, ...] = ()  # what to ask about first, or leave to the user
    rules: tuple[str, ...] = ()  # how to use it correctly, for the full guide
