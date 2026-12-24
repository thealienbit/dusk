"""The autonomous agents that come with Dusk, in every project."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.background_agents import store
from dusk.background_agents.predefined import DOCS_UPKEEP, PREDEFINED, SECURITY_REVIEW
from dusk.background_agents.store import create_agent, list_agents, update_agent
from dusk.registry import ProjectEntry, Registry
from dusk.scaffold import init_project
from dusk.settings import save_settings
from dusk.ui.app import create_app

URL = "/api/projects/demo/agents"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ProjectEntry:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    return _project("demo", {"app": tmp_path / "app"})


def _project(name: str, sources: dict[str, Path]) -> ProjectEntry:
    for path in sources.values():
        path.mkdir()
    init_project(Registry(), name=name, sources=sources, init_git=False, auto_detect_source=False)
    return Registry().get(name)


def test_every_project_has_them_ready_to_run(project: ProjectEntry, tmp_path: Path) -> None:
    save_settings({"defaults": {"agent_preset": "codex"}})
    docs, security = list_agents(project)
    assert (docs.name, security.name) == ("Docs upkeep", "Security review")
    assert docs.instructions == DOCS_UPKEEP.instructions and security.instructions == SECURITY_REVIEW.instructions
    for agent in (docs, security):
        assert (agent.cli, agent.folder) == ("codex", str(tmp_path / "app"))
        assert agent.predefined and not agent.edited
    assert list_agents(project) == [docs, security]  # added once
    assert len(list_agents(_project("other", {"lib": tmp_path / "lib"}))) == 2


def test_they_work_without_a_repository_and_without_a_default_agent(project: ProjectEntry, tmp_path: Path) -> None:
    save_settings({"defaults": {"agent_preset": "shell"}})
    (tmp_path / "app").rmdir()
    assert {(agent.cli, agent.folder) for agent in list_agents(project)} == {("agy", str(project.vault_path))}


def test_a_users_agent_keeps_its_name(project: ProjectEntry) -> None:
    mine = create_agent(
        project, name="docs upkeep", description="", instructions="Mine", cli="claude", folder="app"
    )
    agents = list_agents(project)
    assert mine in agents and not mine.predefined
    assert [agent.name for agent in agents] == ["docs upkeep", "Docs upkeep (Dusk)", "Security review"]


def test_dusk_improves_its_instructions_until_the_user_edits_them(
    project: ProjectEntry, monkeypatch: pytest.MonkeyPatch
) -> None:
    docs, security = list_agents(project)
    update_agent(project, docs.id, 1, cli="claude", folder="vault")  # does not count as an edit of the text
    update_agent(project, security.id, 1, instructions="Mine")
    newer = {key: replace(agent, instructions="Newer") for key, agent in PREDEFINED.items()}
    monkeypatch.setattr(store, "PREDEFINED", newer)
    assert [(agent.instructions, agent.edited) for agent in list_agents(project)] == [("Newer", False), ("Mine", True)]


def test_the_user_can_go_back_to_dusks_instructions(project: ProjectEntry) -> None:
    client = TestClient(create_app())
    docs = client.get(URL).json()["agents"][0]
    [edited, _] = client.put(f"{URL}/{docs['id']}", json={"version": 1, "instructions": "Mine"}).json()["agents"]
    assert edited["edited"] and edited["instructions"] == "Mine"
    assert client.post(f"{URL}/{docs['id']}/reset", json={"version": 1}).status_code == 409
    [back, _] = client.post(f"{URL}/{docs['id']}/reset", json={"version": 2}).json()["agents"]
    assert not back["edited"] and back["instructions"] == DOCS_UPKEEP.instructions


def test_they_cannot_be_deleted_and_others_cannot_be_reset(project: ProjectEntry) -> None:
    mine = create_agent(project, name="Mine", description="", instructions="Mine", cli="claude", folder="app")
    client = TestClient(create_app())
    docs = client.get(URL).json()["agents"][0]
    refused = client.delete(f"{URL}/{docs['id']}")
    assert refused.status_code == 400 and "comes with Dusk" in refused.json()["detail"]
    assert client.post(f"{URL}/{mine.id}/reset", json={"version": 1}).status_code == 400
    assert len(client.delete(f"{URL}/{mine.id}").json()["agents"]) == 2
