"""A project's own rules for agents, which people write in its vault."""

from __future__ import annotations

from dusk.registry import ProjectEntry
from dusk.vault.parser import split_frontmatter

RULES_PATH = "_meta/agents.md"


def project_rules(entry: ProjectEntry) -> str:
    """The project's rules under a heading, or nothing if it has none."""
    try:
        text = (entry.vault_path / RULES_PATH).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    parts = split_frontmatter(text)
    rules = (parts[1] if parts else text).strip()
    return f"# Rules of this project\n{rules}\n" if rules else ""
