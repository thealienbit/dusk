"""Joins the features into the texts agents read."""

from __future__ import annotations

from dusk.agentcontext.feature import Step
from dusk.agentcontext.features import FEATURES

INTRO = """\
You are working with Dusk, a workspace for building software with coding agents. The user sees your work
there: pages in Docs, changes in Code, services in Runtime and drawings in Diagrams. Use these features
without waiting to be asked, so the user can follow, check and steer what you do."""

USER_FIRST = "The user's own instructions and the repository's rules come before this guide."


def full_guide() -> str:
    """Every feature in depth, then how to work with the user."""
    features = "\n\n".join(f"## {feature.title}\n{feature.guide}" for feature in FEATURES)
    rules = _bullets([rule for feature in FEATURES for rule in feature.rules])
    return f"{INTRO}\n\n# Features\n\n{features}\n\n{_workflow('# ')}\n\n# Rules\n{rules}\n"


def short_guide() -> str:
    """The guide for the MCP instructions, which some agents cut when they are long."""
    features = _bullets([f"{feature.title.split(':')[0]}: {feature.summary}" for feature in FEATURES])
    return (
        f"{INTRO}\n\nFeatures (call `dusk_guide` for how to use them, and before you write a page):\n"
        f"{features}\n\n{_workflow('')}\n"
    )


def _workflow(heading: str) -> str:
    steps = "\n".join(
        " ".join([f"{number}. {step.value}", *(f.steps[step] for f in FEATURES if step in f.steps)])
        for number, step in enumerate(Step, start=1)
    )
    limits = _bullets([limit for feature in FEATURES for limit in feature.limits] + [USER_FIRST])
    return f"{heading}How to work with the user\n{steps}\n\n{heading}Limits\n{limits}"


def _bullets(lines: list[str]) -> str:
    return "\n".join(f"- {line}" for line in lines)
