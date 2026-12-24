"""Hands the guide to an agent as Dusk starts it."""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path

from dusk.agentcontext.guide import full_guide
from dusk.common.git import run_git
from dusk.registry import ProjectEntry
from dusk.vault.parser import split_frontmatter

PROJECT_RULES = "_meta/agents.md"


def launch_args(agent: str, entry: ProjectEntry, folder: Path, source: str | None, path: Path) -> list[str]:
    """The options that give an agent the guide, or none if Dusk knows no way to do it.

    What is specific to this session goes in the file `path`, never on the command line: Dusk and
    `runtime.yaml` find services by their command lines, so a project's text there could make an
    agent look like a service, and get it stopped.
    """
    if agent not in ("claude", "codex"):
        return []
    try:
        session = _session(entry, folder, source)
        path.parent.mkdir(parents=True, exist_ok=True)
        if agent == "claude":
            path.write_text(f"{full_guide()}\n{session}", encoding="utf-8")
            return ["--append-system-prompt-file", str(path)]
        # Codex takes its instructions only on the command line. That replaces the user's own
        # setting, so keep their text in front.
        path.write_text(session, encoding="utf-8")
        text = f"{full_guide()}\nBefore anything else, read `{path}`: this session's details and the project's rules."
        if own := _codex_instructions():
            text = f"{own}\n\n{text}"
        return ["-c", f"developer_instructions={json.dumps(text, ensure_ascii=False)}"]
    except Exception:
        return []  # An agent without the guide is better than no agent


def _session(entry: ProjectEntry, folder: Path, source: str | None) -> str:
    """Where this session is, and the project's own rules.

    It leaves out what changes, such as which services are running: tools report that.
    """
    lines = ["# This session", f"- Project: {entry.slug}", f"- Folder: {folder}"]
    if source:
        branch = run_git(folder, ["branch", "--show-current"]).stdout.strip()
        lines += [f"- Repository: {source}", f"- Branch at the start: {branch or 'none'}"]
    else:
        lines.append("- This folder is the project's vault.")
    lines.append(
        "- These features need the `dusk` MCP tools. If you don't have them, tell the user: "
        "`dusk mcp config` shows how to add them."
    )
    rules = entry.vault_path / PROJECT_RULES
    if rules.is_file():
        text = rules.read_text(encoding="utf-8")
        parts = split_frontmatter(text)
        lines += ["", "# Rules of this project", (parts[1] if parts else text).strip()]
    return "\n".join(lines) + "\n"


def _codex_instructions() -> str:
    config = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    try:
        value = tomllib.loads(config.read_text(encoding="utf-8")).get("developer_instructions")
    except (OSError, ValueError):
        return ""
    return value.strip() if isinstance(value, str) else ""
