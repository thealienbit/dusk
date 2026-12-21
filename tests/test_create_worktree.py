"""Tests for creating git worktrees from the agent launcher."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A clone of a remote that has `main` and `feat/remote-only`, plus a local `feat/local`."""
    seed = tmp_path / "seed"
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
    _git(seed, "config", "user.email", "dev@example.com")
    _git(seed, "config", "user.name", "Dev")
    (seed / "app.py").write_text("print('hi')\n", encoding="utf-8")
    _git(seed, "add", "-A")
    _git(seed, "commit", "-qm", "initial")
    _git(seed, "branch", "feat/remote-only")
    clone = tmp_path / "repos" / "backend"
    clone.parent.mkdir()
    subprocess.run(["git", "clone", "-q", str(seed), str(clone)], check=True)
    _git(clone, "branch", "feat/local")
    return clone


@pytest.fixture
def client(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    init_project(reg, name="demo", sources={"backend": repo}, init_git=False, auto_detect_source=False)
    with TestClient(create_app(registry=reg)) as test_client:
        yield test_client


def _create(client: TestClient, **payload: str):
    return client.post("/api/projects/demo/sources/backend/worktrees", json=payload)


def test_branches_list_and_default(client: TestClient):
    res = client.get("/api/projects/demo/sources/backend/branches")
    assert res.status_code == 200, res.text
    data = res.json()
    assert set(data["local"]) == {"main", "feat/local"}
    assert set(data["remote"]) == {"origin/main", "origin/feat/remote-only"}  # no origin/HEAD
    assert data["default"] == "main"


def test_new_branch_uses_default_folder_and_can_start_a_session(client: TestClient, repo: Path):
    res = _create(client, branch="feat/login", base="origin/main")
    assert res.status_code == 200, res.text
    worktree = res.json()["worktree"]
    target = repo.parent / "backend-feat-login"
    assert worktree["path"] == str(target.resolve())
    assert worktree["branch"] == "feat/login"
    assert (target / "app.py").is_file()
    # It must not track the branch it started from, or a push could go there.
    assert _git(repo, "for-each-ref", "--format=%(upstream)", "refs/heads/feat/login") == ""

    session = client.post(
        "/api/projects/demo/terminals", json={"preset": "shell", "cwd": worktree["path"]}
    )
    assert session.status_code == 200, session.text
    assert session.json()["session"]["cwd_label"] == "backend:feat/login"


def test_existing_branches_are_checked_out(client: TestClient, repo: Path):
    local = _create(client, branch="feat/local", folder="../feat/local")
    assert local.status_code == 200, local.text
    assert Path(local.json()["worktree"]["path"]) == (repo.parent / "feat" / "local").resolve()

    remote = _create(client, branch="feat/remote-only", base="main")
    assert remote.status_code == 200, remote.text
    upstream = _git(repo, "for-each-ref", "--format=%(upstream:short)", "refs/heads/feat/remote-only")
    assert upstream == "origin/feat/remote-only"


@pytest.mark.parametrize("name", ["", "-b", "a b", "a..b", "x.lock", "/x", "@{-1}"])
def test_rejects_bad_branch_names(client: TestClient, name: str):
    res = _create(client, branch=name, base="main", folder="../new")
    assert res.status_code == 400
    assert "not a valid branch name" in res.json()["detail"]


def test_rejects_branch_in_use_and_bad_base(client: TestClient, repo: Path):
    in_use = _create(client, branch="main", folder="../other")
    assert in_use.status_code == 400
    assert "already checked out" in in_use.json()["detail"]
    for base in ("", "nope", "--force"):
        res = _create(client, branch="feat/x", base=base)
        assert res.status_code == 400, base
    assert "feat/x" not in _git(repo, "branch", "--list", "feat/x")


def test_rejects_unsafe_folders(client: TestClient, repo: Path):
    (repo.parent / "taken").mkdir()
    other = repo.parent / "other-repo"
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    for folder in (
        "..",
        "../..",
        "../../outside",
        "/tmp/dusk-outside",
        "../taken",
        "inside",
        ".git/inside",
        "../other-repo/inside",
        "../other-repo/.git/inside",
    ):
        res = _create(client, branch="feat/x", base="main", folder=folder)
        assert res.status_code == 400, folder
    assert _git(repo, "worktree", "list", "--porcelain").count("worktree ") == 1
    assert _git(repo, "branch", "--list", "feat/x") == ""


def test_failing_checkout_hook_still_returns_the_worktree(client: TestClient, repo: Path):
    hook = repo / ".git" / "hooks" / "post-checkout"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    res = _create(client, branch="feat/hooked", base="main")
    assert res.status_code == 200, res.text
    assert (repo.parent / "backend-feat-hooked" / "app.py").is_file()
