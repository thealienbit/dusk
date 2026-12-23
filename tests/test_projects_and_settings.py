"""Projects, sources, settings and the theme in Dusk's database (migration 0003)."""

from __future__ import annotations

import json
import multiprocessing
import sqlite3
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.common.errors import DuskError
from dusk.common.git import SourceSpec
from dusk.db import session
from dusk.registry import ProjectEntry, Registry, RegistryError
from dusk.settings import load_appearance, load_settings, save_appearance, save_settings
from dusk.ui.app import create_app
from test_db import PHASE_1_SQL


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "dusk-home"
    monkeypatch.setenv("DUSK_HOME", str(home))
    return home


def _repo(path: Path) -> Path:
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    return path


def _rows(home: Path, sql: str) -> list[tuple]:
    with sqlite3.connect(home / "dusk.db") as conn:
        return conn.execute(sql).fetchall()


# --- import -------------------------------------------------------------------------


def test_registry_settings_and_agent_panel_are_imported_once(home: Path, tmp_path: Path):
    home.mkdir(parents=True)
    vault_a, vault_b = tmp_path / "vault-a", tmp_path / "vault-b"
    registry = {
        "version": 1,
        "projects": {
            "alpha": {
                "name": "Alpha",
                "vault_path": str(vault_a),
                "created_at": "2026-01-02",
                "sources": {
                    "api": {"path": str(tmp_path / "api"), "branch": "develop", "remote": "upstream"},
                    "web": {"path": str(tmp_path / "web")},
                },
            },
            # An old registry stored a source as a plain path.
            "beta": {"name": "Beta", "vault_path": str(vault_b), "sources": {"core": str(tmp_path / "core")}},
        },
    }
    (home / "registry.json").write_text(json.dumps(registry))
    settings = {
        "version": 1,
        "editor": {
            "code_editor": "neovim",
            "neovim_config_mode": "appname",
            "neovim_appname": "lazy",
            "neovim_restore_session": False,
            "terminal_font_family": "Iosevka",
            "terminal_font_size": 40,
        },
        "defaults": {"agent_preset": "claude"},
    }
    (home / "settings.json").write_text(json.dumps(settings))
    # A phase 1 database with the agent panel saved as a ui_state section.
    with sqlite3.connect(home / "dusk.db") as conn:
        conn.executescript(PHASE_1_SQL)
        conn.execute(
            "INSERT INTO ui_state VALUES ('', 'agent_panel', '{\"open\": true, \"width\": 700}', 'x')"
        )
        conn.execute("INSERT INTO ui_state VALUES ('alpha', 'code', '{\"repo\": \"api\"}', 'x')")

    projects = {p.slug: p for p in Registry().list_projects()}
    assert list(projects) == ["alpha", "beta"]
    alpha = projects["alpha"]
    assert (alpha.name, alpha.vault_path, alpha.created_at) == ("Alpha", vault_a.resolve(), "2026-01-02")
    assert alpha.source_configs == {
        "api": SourceSpec(path=(tmp_path / "api").resolve(), branch="develop", remote="upstream"),
        "web": SourceSpec(path=(tmp_path / "web").resolve(), branch="main", remote="origin"),
    }
    assert projects["beta"].source_configs == {"core": SourceSpec(path=(tmp_path / "core").resolve())}

    ed = load_settings()["editor"]
    assert ed["code_editor"] == "neovim" and ed["neovim_enabled"] is True
    assert (ed["neovim_config_mode"], ed["neovim_appname"]) == ("appname", "lazy")
    assert ed["neovim_restore_session"] is False
    assert (ed["terminal_font_family"], ed["terminal_font_size"]) == ("Iosevka", 22)
    assert load_settings()["defaults"] == {"agent_preset": "claude"}
    assert load_appearance() == {"theme": None, "dark_theme": None}

    assert _rows(home, "SELECT agent_panel_open, agent_panel_width FROM app_ui") == [(1, 700)]
    # The project's own phase 1 state went on to the Code tables (migration 0004).
    from dusk.ui.state.code import load_code_state

    assert load_code_state("alpha") == {"repo": "api"}
    imported = json.loads(_rows(home, "SELECT value FROM meta WHERE key = 'imported_files'")[0][0])
    assert str(home / "registry.json") in imported and str(home / "settings.json") in imported

    # The files are left as they were, and never written again.
    Registry().remove("beta")
    save_settings({"defaults": {"agent_preset": "codex"}})
    assert json.loads((home / "registry.json").read_text()) == registry
    assert json.loads((home / "settings.json").read_text()) == settings


def test_a_new_install_starts_empty_with_default_settings(home: Path):
    assert Registry().list_projects() == []
    assert load_settings()["editor"]["code_editor"] == "codemirror"
    assert _rows(home, "SELECT count(*) FROM app_settings") == [(1,)]
    assert not (home / "registry.json").exists()


# --- registry -----------------------------------------------------------------------


def _source_ids(home: Path, slug: str) -> dict[str, int]:
    return dict(
        _rows(
            home,
            "SELECT s.name, s.id FROM project_sources s JOIN projects p ON p.id = s.project_id "
            f"WHERE p.slug = '{slug}'",
        )
    )


def test_registry_changes_keep_source_ids(home: Path, tmp_path: Path):
    reg = Registry()
    vault = tmp_path / "vault"
    reg.upsert(ProjectEntry(slug="demo", name="Demo", vault_path=vault))
    api, web = _repo(tmp_path / "api"), _repo(tmp_path / "web")
    reg.add_source("demo", "api", api)
    reg.add_source("demo", "web", web, branch="dev", remote="fork")
    ids = _source_ids(home, "demo")

    entry = reg.set_source_branch("demo", "api", "release")
    assert entry.source_configs["api"] == SourceSpec(path=api.resolve(), branch="release")
    # Re-saving the whole entry, as init_project does, matches sources by name.
    entry.name = "Demo 2"
    reg.upsert(entry)
    assert _source_ids(home, "demo") == ids
    assert reg.get("demo").name == "Demo 2"
    assert reg.get("demo").source_configs["web"] == SourceSpec(path=web.resolve(), branch="dev", remote="fork")

    reg.remove_source("demo", "web")
    assert list(reg.get("demo").source_configs) == ["api"]
    assert _source_ids(home, "demo") == {"api": ids["api"]}
    assert reg.match_path(api / "src") is not None and reg.match_path(api / "src").slug == "demo"

    with pytest.raises(RegistryError, match="is not registered on project"):
        reg.remove_source("demo", "web")
    with pytest.raises(RegistryError, match="tracked branch name cannot be empty"):
        reg.set_source_branch("demo", "api", "  ")
    with pytest.raises(RegistryError, match=r"available: demo"):
        reg.get("missing")
    assert reg.exists("Demo") and not reg.exists("missing")


def test_removing_a_project_removes_its_sources(home: Path, tmp_path: Path):
    reg = Registry()
    for slug in ("keep", "drop"):
        reg.upsert(ProjectEntry(slug=slug, name=slug, vault_path=tmp_path / slug))
        reg.add_source(slug, "app", _repo(tmp_path / f"{slug}-app"))
    reg.remove("drop")
    assert [p.slug for p in reg.list_projects()] == ["keep"]
    assert _rows(home, "SELECT count(*) FROM project_sources") == [(1,)]
    # The database itself cascades, not only the Python code.
    with sqlite3.connect(home / "dusk.db") as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("DELETE FROM projects WHERE slug = 'keep'")
    assert _rows(home, "SELECT count(*) FROM project_sources") == [(0,)]


def _add_sources(args: tuple[str, str, list[str], str]) -> None:
    import os

    home, base, slugs, prefix = args
    os.environ["DUSK_HOME"] = home
    from dusk.registry import Registry as Reg

    reg = Reg()
    for i in range(15):
        for slug in slugs:
            reg.add_source(slug, f"{prefix}{i}", Path(base) / "repo")


def test_two_processes_changing_projects_at_once_lose_nothing(home: Path, tmp_path: Path):
    reg = Registry()
    for slug in ("alpha", "beta", "shared"):
        reg.upsert(ProjectEntry(slug=slug, name=slug, vault_path=tmp_path / slug))
    _repo(tmp_path / "repo")
    context = multiprocessing.get_context("spawn")
    with context.Pool(2) as pool:
        pool.map(
            _add_sources,
            [
                (str(home), str(tmp_path), ["alpha", "shared"], "a"),
                (str(home), str(tmp_path), ["beta", "shared"], "b"),
            ],
        )
    assert len(reg.get("alpha").source_configs) == 15
    assert len(reg.get("beta").source_configs) == 15
    assert len(reg.get("shared").source_configs) == 30


# --- settings and appearance --------------------------------------------------------


def test_settings_changes_keep_the_other_fields(home: Path):
    save_settings({"editor": {"terminal_font_size": 16}})
    save_settings({"defaults": {"agent_preset": "codex"}})
    current = load_settings()
    assert current["editor"]["terminal_font_size"] == 16
    assert current["defaults"]["agent_preset"] == "codex"
    save_settings({"editor": {"neovim_enabled": True}})
    assert load_settings()["editor"]["code_editor"] == "neovim"
    # The database refuses values outside its checks, whatever the code does.
    with pytest.raises(sqlite3.IntegrityError):
        with sqlite3.connect(home / "dusk.db") as conn:
            conn.execute("UPDATE app_settings SET code_editor = 'emacs'")


def test_appearance_is_saved_separately_from_the_settings(home: Path):
    assert save_appearance({"theme": "dark"}) == {"theme": "dark", "dark_theme": None}
    assert save_appearance({"dark_theme": "dim"}) == {"theme": "dark", "dark_theme": "dim"}
    # Saving the settings page's draft leaves the theme alone.
    save_settings({"editor": {"terminal_font_size": 14}, "defaults": {"agent_preset": "agy"}})
    assert load_appearance() == {"theme": "dark", "dark_theme": "dim"}
    for bad in ({"theme": "blue"}, {"dark_theme": "light"}, {"colour": "red"}, "dark"):
        with pytest.raises(DuskError):
            save_appearance(bad)  # type: ignore[arg-type]


def test_settings_api_returns_and_saves_the_theme(home: Path):
    with TestClient(create_app(registry=Registry())) as client:
        assert client.get("/api/settings").json()["appearance"] == {"theme": None, "dark_theme": None}
        res = client.put("/api/settings/appearance", json={"theme": "light", "dark_theme": "dark"})
        assert res.status_code == 200, res.text
        assert client.get("/api/settings").json()["appearance"] == {"theme": "light", "dark_theme": "dark"}
        assert client.put("/api/settings/appearance", json={"theme": "x"}).status_code == 400
        res = client.put("/api/settings", json={"editor": {"terminal_font_size": 15}})
        assert res.json()["appearance"]["theme"] == "light"
        assert res.json()["settings"]["editor"]["terminal_font_size"] == 15


def test_registry_reads_the_database_it_was_created_with(home: Path, tmp_path: Path, monkeypatch):
    reg = Registry()
    reg.upsert(ProjectEntry(slug="first", name="first", vault_path=tmp_path / "v"))
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "other-home"))
    assert [p.slug for p in reg.list_projects()] == ["first"]
    assert Registry().list_projects() == []
    with session(home / "dusk.db"):
        pass
