"""Hands the guide, and the task of a background agent, to an agent as Dusk starts it."""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path

from dusk.agentcontext.guide import full_guide
from dusk.agentcontext.rules import project_rules
from dusk.common.git import run_git
from dusk.registry import ProjectEntry

# How Claude knows the tool that a background agent reports its status with
REPORT_TOOL = "mcp__dusk__report_agent_run"

REPORTING = """\
# Reporting

The user sees your status on a card in Dusk. Call `report_agent_run` of the `dusk` tools with run `{run}`:
- `working` when you start, and when you go on after an answer.
- `needs_you` before you ask me something or wait for me. The summary is what you need.
- `done` when you have finished. The summary is what came of it.

If you don't have this tool, leave this out and don't mention it."""


def launch_args(
    agent: str, entry: ProjectEntry, folder: Path, source: str | None, path: Path, task: Path | None = None
) -> list[str]:
    """The options that give an agent the guide, or none if Dusk knows no way to do it.

    What is specific to this session goes in the file `path`, never on the command line: Dusk and
    `runtime.yaml` find services by their command lines, so a project's text there could make an
    agent look like a service, and get it stopped.

    `task` is the file with what a background agent has to do. Claude gets its text here, because it
    asks before it reads a file outside its folder. See `task_args` for the others.
    """
    if agent not in ("claude", "codex"):
        return []
    try:
        session = _session(entry, folder, source)
        path.parent.mkdir(parents=True, exist_ok=True)
        if agent == "claude":
            text = f"{full_guide()}\n{session}"
            if task:
                text += f"\n# Your task\n{task.read_text(encoding='utf-8')}\n"
            path.write_text(text, encoding="utf-8")
            # A run may report its status without asking the user each time
            allowed = ["--allowedTools", REPORT_TOOL] if task else []
            return [*allowed, "--append-system-prompt-file", str(path)]
        # Codex takes its instructions only on the command line. That replaces the user's own
        # setting, so keep their text in front.
        path.write_text(session, encoding="utf-8")
        text = f"{full_guide()}\nBefore anything else, read `{path}`: this session's details and the project's rules."
        if own := _codex_instructions():
            text = f"{own}\n\n{text}"
        return ["-c", f"developer_instructions={json.dumps(text, ensure_ascii=False)}"]
    except Exception:
        return []  # An agent without the guide is better than no agent


def task_text(task: str, run: str) -> str:
    """What a background agent is told: its task, and how to report on this run."""
    return f"{task}\n\n{REPORTING.format(run=run)}"


def task_args(agent: str, task: Path) -> list[str]:
    """The options that make an agent start on the task in a file, without the user typing.

    The task itself stays off the command line, for the reason given in `launch_args`.
    """
    prompt = f"Read `{task}` and do the task in it."
    if agent == "claude":
        return [f'Do the task under "Your task" in your instructions. If it is not there: {prompt}']
    if agent == "opencode":
        return ["--prompt", prompt]
    if agent == "agy":
        return ["--prompt-interactive", prompt]
    return [prompt]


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
    text = "\n".join(lines) + "\n"
    rules = project_rules(entry)
    return f"{text}\n{rules}" if rules else text


def _codex_instructions() -> str:
    config = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    try:
        value = tomllib.loads(config.read_text(encoding="utf-8")).get("developer_instructions")
    except (OSError, ValueError):
        return ""
    return value.strip() if isinstance(value, str) else ""
