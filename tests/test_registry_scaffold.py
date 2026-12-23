from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dusk.registry import Registry
from dusk.scaffold import add_area, init_project
from dusk.vault.audit import audit


def _init_git_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "Test"], check=True)
    (path / "README.md").write_text("# Sample\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(path), "commit", "-qm", "initial"], check=True)


def test_init_creates_app_owned_vault_and_auto_detects_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "dusk-home"
    monkeypatch.setenv("DUSK_HOME", str(home))
    repo = tmp_path / "acme-api"
    _init_git_repo(repo)

    reg = Registry()
    res = init_project(reg, cwd=repo)

    assert not res.attached
    assert res.project.slug == "acme-api"
    assert res.project.vault_path == (home / "vaults" / "acme-api").resolve()
    assert res.project.sources == {"acme-api": repo.resolve()}
    assert (res.project.vault_path / "_meta" / "vault.json").is_file()
    assert (res.project.vault_path / "Home.md").is_file()
    assert (res.project.vault_path / "_meta" / "WRITING.md").is_file()
    assert (res.project.vault_path / ".git").is_dir()

    # Freshly scaffolded vault must pass graph audit with zero findings.
    findings = audit(res.project.vault_path, graph_only=True)
    assert findings == []


def test_init_with_explicit_vault_path_attaches_existing_without_overwriting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    custom_vault = tmp_path / "custom-docs"

    first = init_project(reg, name="alpha", vault_path=custom_vault, auto_detect_source=False)
    assert not first.attached
    sentinel = custom_vault / "Home.md"
    sentinel.write_text(sentinel.read_text(encoding="utf-8") + "\n<!-- sentinel -->\n", encoding="utf-8")

    # Second init pointing at the same existing vault attaches non-destructively.
    second = init_project(reg, name="alpha-attached", vault_path=custom_vault, auto_detect_source=False)
    assert second.attached
    assert second.created_files == []
    assert "<!-- sentinel -->" in sentinel.read_text(encoding="utf-8")


def test_registry_path_matching_and_source_management(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    repo_a = tmp_path / "repos" / "service-a"
    repo_b = tmp_path / "repos" / "service-a" / "nested-b"
    repo_a.mkdir(parents=True)
    repo_b.mkdir(parents=True)

    init_project(reg, name="proj-a", sources={"svc-a": repo_a}, auto_detect_source=False)
    init_project(reg, name="proj-b", sources={"svc-b": repo_b}, auto_detect_source=False)

    # Most specific path wins.
    matched_b = reg.match_path(repo_b / "src")
    assert matched_b is not None and matched_b.slug == "proj-b"

    matched_a = reg.match_path(repo_a)
    assert matched_a is not None and matched_a.slug == "proj-a"

    # Add area updates vault.json and creates folder.
    proj_a = reg.get("proj-a")
    areas = add_area(proj_a.vault_path, "billing-engine")
    assert "billing-engine" in areas
    assert (proj_a.vault_path / "systems" / "billing-engine").is_dir()

    # Remove source & unregister.
    reg.remove_source("proj-a", "svc-a")
    assert reg.get("proj-a").sources == {}
    reg.remove("proj-a")
    assert not reg.exists("proj-a")
