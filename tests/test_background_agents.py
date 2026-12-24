"""Autonomous agents that the user designs in a chat: saving, listing and changing them."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from sqlalchemy import func, select

from dusk.background_agents import store
from dusk.background_agents.store import AgentConfig, create_agent, list_agents, update_agent
from dusk.common.errors import DuskError
from dusk.db import session
from dusk.db.models import BackgroundAgent, ProjectSource
from dusk.mcp.server import build_server
from dusk.registry import ProjectEntry, Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ProjectEntry:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(store, "PREDEFINED", {})  # only the agents a test makes
    return _project(tmp_path, "demo")


def _project(tmp_path: Path, name: str) -> ProjectEntry:
    repo = tmp_path / f"{name}-app"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    subprocess.run(
        ["git", "-C", str(repo), *identity, "commit", "-q", "--allow-empty", "-m", "start"], check=True
    )
    init_project(Registry(), name=name, sources={"app": repo}, init_git=False, auto_detect_source=False)
    return Registry().get(name)


def _create(project: ProjectEntry, **changes: Any) -> AgentConfig:
    settings = {
        "name": "Security review",
        "description": "Looks for security problems",
        "instructions": "Review the code. Report what you find.",
        "cli": "claude",
        "folder": "app",
    }
    return create_agent(project, **{**settings, **changes})


def _source_of(name: str) -> str | None:
    with session() as s:
        return s.scalar(
            select(ProjectSource.name).join(BackgroundAgent).where(BackgroundAgent.name == name)
        )


def test_an_agent_is_saved_with_its_settings(project: ProjectEntry) -> None:
    saved = _create(project, name="  Security   review ", instructions="\nReview the code.\n")
    assert saved.name == "Security review" and saved.instructions == "Review the code."
    assert saved.cli == "claude" and saved.version == 1
    assert saved.folder == str(project.sources["app"].resolve())
    assert list_agents(project) == [saved]


def test_an_agent_can_work_in_the_vault_a_worktree_or_a_subfolder(project: ProjectEntry, tmp_path: Path) -> None:
    repo = project.sources["app"]
    worktree = tmp_path / "app-fix"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-b", "fix", str(worktree)], check=True)
    (repo / "src").mkdir()
    assert _create(project, name="docs", folder="vault").folder == str(project.vault_path.resolve())
    assert _create(project, name="fixer", folder="app:fix").folder == str(worktree.resolve())
    assert _create(project, name="part", folder=str(repo / "src")).folder == str((repo / "src").resolve())
    assert [_source_of(name) for name in ("docs", "fixer", "part")] == [None, "app", "app"]


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"name": "  "}, "needs a name"),
        ({"instructions": "\n"}, "needs instructions"),
        ({"cli": "gemini"}, "Choose one of: agy, claude, codex, opencode, cursor"),
        ({"cli": "shell"}, "Unknown agent CLI 'shell'"),
        ({"folder": ""}, "needs a folder"),
        ({"folder": "/"}, "is not part of project 'demo'"),
        ({"name": "SECURITY review"}, "already has an agent named 'Security review'"),
    ],
)
def test_wrong_settings_are_refused(project: ProjectEntry, changes: dict[str, str], reason: str) -> None:
    saved = _create(project)
    with pytest.raises(DuskError, match=reason):
        _create(project, **{"name": "Another", **changes})
    with pytest.raises(DuskError, match=reason):
        other = _create(project, name="Other")
        fields = {"new_name" if key == "name" else key: value for key, value in changes.items()}
        update_agent(project, "Other", other.version, **fields)
    assert saved in list_agents(project)


def test_a_folder_that_does_not_exist_is_refused(project: ProjectEntry) -> None:
    with pytest.raises(DuskError, match="does not exist"):
        _create(project, folder=str(project.sources["app"] / "missing"))
    assert list_agents(project) == []


def test_an_edit_changes_only_what_it_is_given(project: ProjectEntry) -> None:
    saved = _create(project)
    edited = update_agent(project, "security review", 1, new_name="Security Review", folder="vault")
    assert edited.name == "Security Review" and edited.folder == str(project.vault_path.resolve())
    assert (edited.version, edited.instructions, edited.cli) == (2, saved.instructions, saved.cli)
    assert _source_of("Security Review") is None
    with pytest.raises(DuskError, match="Nothing to change"):
        update_agent(project, "Security Review", 2)
    with pytest.raises(DuskError, match="no agent named 'docs'. Its agents: 'Security Review'"):
        update_agent(project, "docs", 1, cli="codex")


def test_an_edit_of_an_older_version_is_refused(project: ProjectEntry) -> None:
    _create(project)
    update_agent(project, "Security review", 1, cli="codex")
    with pytest.raises(DuskError, match="at version 2, not 1"):
        update_agent(project, "Security review", 1, cli="opencode")
    assert list_agents(project)[0].cli == "codex"


def test_agents_belong_to_their_project(project: ProjectEntry, tmp_path: Path) -> None:
    other = _project(tmp_path, "other")
    _create(project)
    _create(other)
    Registry().remove_source("demo", "app")
    assert list_agents(project)[0].folder == str((tmp_path / "demo-app").resolve())

    Registry().remove("demo")
    assert list_agents(project) == [] and len(list_agents(other)) == 1
    with session() as s:
        assert s.scalar(select(func.count()).select_from(BackgroundAgent)) == 1


def test_an_agent_is_designed_over_mcp(project: ProjectEntry) -> None:
    async def talk() -> None:
        async with Client(build_server(project=project)) as agent:

            async def call(tool: str, **arguments: Any) -> Any:
                result = await agent.call_tool(tool, arguments)
                text = result.content[0].text
                return text if result.is_error else json.loads(text)

            tools = {tool.name: tool for tool in (await agent.list_tools()).tools}
            for name in ("create_background_agent", "update_background_agent"):
                assert "wait until they agree" in " ".join((tools[name].description or "").split())

            settings = {"name": "Docs", "description": "", "instructions": "Update docs.", "folder": "vault"}
            assert "Unknown agent CLI" in await call("create_background_agent", cli="gemini", **settings)
            created = (await call("create_background_agent", cli="codex", **settings))["created"]
            assert (await call("list_background_agents"))["agents"] == [created]
            edit = {"name": "Docs", "version": created["version"], "description": "Keeps docs current"}
            assert (await call("update_background_agent", **edit))["updated"]["version"] == 2
            assert "was changed since you read it" in await call("update_background_agent", **edit)

    asyncio.run(talk())


def test_the_page_lists_and_changes_agents(project: ProjectEntry) -> None:
    saved = _create(project)
    client = TestClient(create_app())
    url = "/api/projects/demo/agents"
    [shown] = client.get(url).json()["agents"]
    assert shown["name"] == "Security review" and shown["instructions"] == saved.instructions
    assert (shown["folder_label"], shown["folder_exists"]) == ("app", True)

    edit = {"version": 1, "name": "Audit / security", "cli": "codex", "folder": "vault"}
    [edited] = client.put(f"{url}/{saved.id}", json=edit).json()["agents"]
    assert (edited["id"], edited["name"], edited["cli"], edited["version"]) == (saved.id, "Audit / security", "codex", 2)
    assert edited["folder_label"] == "vault" and edited["description"] == saved.description

    stale = client.put(f"{url}/{saved.id}", json=edit)
    assert stale.status_code == 409 and "was changed since you read it" in stale.json()["detail"]
    wrong = client.put(f"{url}/{saved.id}", json={"version": 2, "folder": "/"})
    assert wrong.status_code == 400 and "is not part of project" in wrong.json()["detail"]

    assert client.delete(f"{url}/{saved.id}").json() == {"agents": []}
    assert client.delete(f"{url}/{saved.id}").status_code == 400


def test_the_page_marks_an_agent_whose_folder_is_gone(project: ProjectEntry) -> None:
    folder = project.sources["app"] / "src"
    folder.mkdir()
    _create(project, folder=str(folder))
    folder.rmdir()
    client = TestClient(create_app())
    [shown] = client.get("/api/projects/demo/agents").json()["agents"]
    assert shown["folder_exists"] is False
    # Its other settings can still be changed
    body = {"version": 1, "description": "New"}
    assert client.put(f"/api/projects/demo/agents/{shown['id']}", json=body).status_code == 200


def test_the_page_of_one_project_cannot_reach_anothers_agents(project: ProjectEntry, tmp_path: Path) -> None:
    other = _project(tmp_path, "other")
    theirs = _create(other)
    client = TestClient(create_app())
    url = f"/api/projects/demo/agents/{theirs.id}"
    for answer in (client.put(url, json={"version": 1, "cli": "codex"}), client.delete(url)):
        assert answer.status_code == 400 and answer.json()["detail"] == "This agent no longer exists"
    assert client.get("/api/projects/demo/agents").json() == {"agents": []}
    assert client.get("/api/projects/missing/agents").status_code == 404
    assert list_agents(other) == [theirs]
