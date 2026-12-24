"""What agents are told about Dusk, and that it keeps up with the features."""

from __future__ import annotations

import asyncio
import re
import shlex
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from dusk.agentcontext.features import FEATURES
from dusk.agentcontext.guide import full_guide, short_guide
from dusk.agentcontext.launch import launch_args
from dusk.agentcontext.setup import setup_guide
from dusk.cli import build_parser
from dusk.excalidraw.guide import diagram_guide
from dusk.mcp.server import HAS_RULES, NOT_SELECTED, SELECTED, build_server
from dusk.registry import ProjectEntry, Registry
from dusk.runtime.manifest import parse_manifest, validate_manifest
from dusk.scaffold import init_project


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ProjectEntry:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "feat/login", str(repo)], check=True)
    init_project(Registry(), name="demo", sources={"app": repo}, init_git=False, auto_detect_source=False)
    return Registry().get("demo")


def test_the_guide_covers_every_mcp_tool(project: ProjectEntry) -> None:
    tools = {tool.name for tool in asyncio.run(build_server().list_tools())}
    described = [name for feature in FEATURES for name in feature.tools]
    assert sorted(described) == sorted(tools), "update the feature's file in src/dusk/agentcontext/features/"
    for feature in FEATURES:
        missing = [name for name in feature.tools if f"`{name}`" not in feature.guide]
        assert not missing, f"the guide of '{feature.title}' does not say what these are for"


def test_the_mcp_instructions_leave_room_for_a_projects_own_servers() -> None:
    # Claude Code cuts instructions at 4,096 characters, and the project's servers come last.
    for opening in (NOT_SELECTED, SELECTED + HAS_RULES):
        assert len(opening + short_guide()) < 3200


def test_agents_get_the_setup_steps_for_the_selected_project(project: ProjectEntry) -> None:
    async def ask(topic: str, **options: Any) -> tuple[bool, str]:
        async with Client(build_server(**options)) as agent:
            result = await agent.call_tool("dusk_guide", {"topic": topic})
            return bool(result.is_error), result.content[0].text

    assert asyncio.run(ask("setup", project=project)) == (False, setup_guide("demo"))
    assert "<slug>" not in setup_guide("demo")
    failed, text = asyncio.run(ask("setup"))
    assert failed and "select_project" in text
    assert asyncio.run(ask("other", project=project))[0]


def test_the_setup_steps_name_only_what_exists(project: ProjectEntry) -> None:
    guide = setup_guide("demo")
    example = re.search(r"```yaml\n(.*?)```", guide, re.S)
    assert example
    manifest = parse_manifest(example.group(1), project.vault_path / "_meta" / "runtime.yaml")
    assert validate_manifest(project, manifest) == []

    commands = re.findall(r"`(dusk [^`]+)`", guide)
    assert any(command.startswith("dusk run up") for command in commands)
    for command in commands:
        build_parser().parse_args(shlex.split(command)[1:])  # exits if the command is unknown

    settings = {name for part in ("infra", "services") for item in manifest.to_dict()[part].values() for name in item}
    fields = {"source_repo", "source_paths", "audit_assertions", "last_validated_commit"}
    drawings = {"shared_envs", "ui_design", "ui_components", "ui_"}
    known = {tool.name for tool in asyncio.run(build_server().list_tools())}
    known |= set(diagram_guide()["layouts"]) | settings | fields | drawings
    assert set(re.findall(r"`([a-z]+_[a-z_]*)`", guide)) <= known


def test_claude_gets_the_guide_the_session_and_the_projects_rules(project: ProjectEntry, tmp_path: Path) -> None:
    rules = project.vault_path / "_meta" / "agents.md"
    rules.write_text("---\ntype: meta\n---\nTest payments in the sandbox.\n", encoding="utf-8")
    path = tmp_path / "guides" / "one.md"
    args = launch_args("claude", project, project.sources["app"], "app", path)
    assert args == ["--append-system-prompt-file", str(path)]
    text = path.read_text(encoding="utf-8")
    assert text.startswith(full_guide())
    assert "- Project: demo" in text and "- Branch at the start: feat/login" in text
    assert text.endswith("# Rules of this project\nTest payments in the sandbox.\n")

    launch_args("claude", project, project.vault_path, None, path)
    assert "This folder is the project's vault." in path.read_text(encoding="utf-8")


def test_agents_read_the_projects_rules_over_mcp(project: ProjectEntry) -> None:
    async def ask(**options: Any) -> tuple[str, str, str]:
        async with Client(build_server(**options)) as agent:
            guide = (await agent.call_tool("dusk_guide", {})).content[0].text
            selected = (await agent.call_tool("select_project", {"project": "demo"})).content[0].text
            return agent.instructions or "", guide, selected

    assert asyncio.run(ask(project=project))[1] == full_guide()
    rules = project.vault_path / "_meta" / "agents.md"
    rules.write_text("---\ntype: meta\n---\n\n", encoding="utf-8")
    instructions, _, selected = asyncio.run(ask(project=project))
    assert HAS_RULES not in instructions and "own rules" not in selected

    rules.write_text("Test payments in the sandbox.\n", encoding="utf-8")
    instructions, guide, selected = asyncio.run(ask(project=project))
    assert HAS_RULES in instructions and "own rules" in selected
    assert guide == f"{full_guide()}\n# Rules of this project\nTest payments in the sandbox.\n"
    # Outside the project's folders, the agent hears about the rules when it selects the project.
    instructions, guide, selected = asyncio.run(ask())
    assert HAS_RULES not in instructions and guide == full_guide() and "own rules" in selected


def test_codex_keeps_the_users_instructions_and_project_text_off_the_command_line(
    project: ProjectEntry, tmp_path: Path
) -> None:
    (project.vault_path / "_meta" / "agents.md").write_text("Run uvicorn app.main:app.\n", encoding="utf-8")
    config = tmp_path / "codex" / "config.toml"
    config.parent.mkdir()
    config.write_text('developer_instructions = "Answer in French — always."\n', encoding="utf-8")
    path = tmp_path / "one.md"
    option, value = launch_args("codex", project, project.sources["app"], "app", path)
    text = tomllib.loads(value)["developer_instructions"]
    assert option == "-c" and text.startswith("Answer in French — always.\n\n") and full_guide() in text
    assert str(path) in text and "uvicorn" not in text
    assert "Run uvicorn app.main:app." in path.read_text(encoding="utf-8")


def test_agents_start_without_the_guide_if_it_cannot_be_given(project: ProjectEntry, tmp_path: Path) -> None:
    folder = project.sources["app"]
    assert launch_args("cursor", project, folder, "app", tmp_path / "one.md") == []
    (tmp_path / "file").write_text("")
    assert launch_args("claude", project, folder, "app", tmp_path / "file" / "one.md") == []
