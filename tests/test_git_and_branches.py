from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.common.errors import DuskError
from dusk.common.git import SourceSpec
from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app
from dusk.vault.audit import audit
from dusk.vault.git_sync import configure_vault_git, pull_vault, push_vault, vault_git_status


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return res.stdout.strip()


def _init_repo_with_origin(tmp_path: Path, name: str) -> tuple[Path, Path, str]:
    remote = tmp_path / f"{name}-remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)

    repo = tmp_path / name
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "remote", "add", "origin", str(remote))
    (repo / "app.py").write_text("def main():\n    return 'v1'\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-qm", "v1 on main")
    _git(repo, "push", "-q", "-u", "origin", "main")
    sha = _git(repo, "rev-parse", "--short", "HEAD")
    return repo, remote, sha


def test_audit_tracks_configured_branch_ref_while_checkout_is_dirty_feature_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    repo, _, main_sha = _init_repo_with_origin(tmp_path, "service")

    reg = Registry()
    res = init_project(
        reg,
        name="demo",
        sources={"service": SourceSpec(path=repo, branch="main", remote="origin")},
        areas=["service"],
        init_git=True,
        auto_detect_source=False,
    )
    vault = res.project.open_vault()
    page = vault.create(
        "system",
        "Service Core",
        area="service",
        frontmatter={
            "source_repo": "service",
            "source_paths": ["app.py"],
            "last_validated_commit": main_sha,
        },
    )["path"]
    vault.update(
        page,
        [
            {
                "op": "replace_text",
                "old": "  - kind: path_exists\n    path: path/to/file-or-dir\n  - kind: file_contains\n    path: path/to/file.py\n    pattern: 'regex that must match'",
                "new": "  - kind: file_contains\n    path: app.py\n    pattern: \"return 'v1'\"",
            }
        ],
    )
    vault.update("systems/overview.md", [{"op": "append", "content": f"- [[{page.removesuffix('.md')}]]"}])

    # Switch local checkout to a feature branch and break app.py + leave uncommitted edits!
    _git(repo, "switch", "-q", "-c", "feat/wip")
    (repo / "app.py").write_text("def main():\n    return 'broken-wip'\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-qm", "wip commit on feature branch")
    feat_sha = _git(repo, "rev-parse", "--short", "HEAD")
    (repo / "app.py").write_text("uncommitted dirty edit\n", encoding="utf-8")

    # Audit against origin/main MUST remain clean despite feature branch + dirty working tree!
    findings = audit(res.project.vault_path, roots=res.project.source_configs)
    assert findings == []

    # Attempting to record the unmerged feature-branch commit as last_validated_commit is refused!
    with pytest.raises(DuskError, match="not on tracked branch"):
        vault.update(page, [{"op": "set_frontmatter", "field": "last_validated_commit", "value": feat_sha}])

    # Now advance origin/main with a real change -> audit detects drift cleanly.
    _git(repo, "checkout", "--", "app.py")
    _git(repo, "switch", "-q", "main")
    (repo / "app.py").write_text("def main():\n    return 'v2'\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-qm", "v2 on main")
    _git(repo, "push", "-q", "origin", "main")
    _git(repo, "switch", "-q", "feat/wip")

    drift = audit(res.project.vault_path, roots=res.project.source_configs)
    assert any(f.level == "drift" for f in drift)


def test_pre_push_hook_blocks_raw_git_push_and_dusk_push_gates_on_audit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    repo, _, main_sha = _init_repo_with_origin(tmp_path, "api")

    vault_remote = tmp_path / "vault-remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(vault_remote)], check=True)

    reg = Registry()
    res = init_project(
        reg,
        name="team-docs",
        sources={"api": SourceSpec(path=repo, branch="main", remote="origin")},
        areas=["api"],
        init_git=True,
        auto_detect_source=False,
    )
    entry = res.project
    vault = entry.open_vault()

    # Configure vault git remote and author.
    status = configure_vault_git(
        entry.vault_path,
        remote_url=str(vault_remote),
        branch="main",
        user_name="Docs Bot",
        user_email="docs@example.com",
    )
    assert status["hook_installed"] is True
    assert status["remote_url"] == str(vault_remote)

    # Create a local work/ epic (must NEVER be committed/pushed) and a system page with a broken link.
    vault.create("epic", "Local Draft")
    sys_page = vault.create(
        "system",
        "API",
        area="api",
        frontmatter={
            "source_repo": "api",
            "source_paths": ["app.py"],
            "last_validated_commit": main_sha,
        },
    )["path"]
    vault.update(
        sys_page,
        [
            {
                "op": "replace_text",
                "old": "  - kind: path_exists\n    path: path/to/file-or-dir\n  - kind: file_contains\n    path: path/to/file.py\n    pattern: 'regex that must match'",
                "new": "  - kind: file_contains\n    path: app.py\n    pattern: 'def main'",
            }
        ],
    )
    # Deliberately NOT linked from systems/overview.md yet -> unreachable error!

    # 1. Dusk push MUST refuse while audit has errors.
    blocked = push_vault(entry, message="initial docs")
    assert blocked["pushed"] is False
    assert blocked["blocked_by_audit"] is True
    assert blocked["error_count"] >= 1

    # 2. Direct raw `git push` MUST be blocked by the pre-push hook!
    _git(entry.vault_path, "add", "-A")
    _git(entry.vault_path, "commit", "-qm", "attempt bypass")
    raw_push = subprocess.run(
        ["git", "-C", str(entry.vault_path), "push", "-u", "origin", "main"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert raw_push.returncode != 0
    assert "direct 'git push' is disabled" in raw_push.stderr

    # 3. Fix the audit issue (link from systems/overview.md) -> dusk push succeeds!
    vault.update("systems/overview.md", [{"op": "append", "content": f"- [[{sys_page.removesuffix('.md')}]]"}])
    pushed = push_vault(entry, message="docs: add API overview")
    assert pushed["pushed"] is True
    assert pushed["blocked_by_audit"] is False
    assert pushed["committed"] is True

    # Verify work/ was NOT pushed to remote!
    remote_files = _git(vault_remote, "ls-tree", "-r", "--name-only", "main").splitlines()
    assert "systems/api/api.md" in remote_files
    assert not any(f.startswith("work/") for f in remote_files)

    # 4. Verify pull_vault works cleanly via UI API as well.
    client = TestClient(create_app(registry=reg))
    assert client.get("/api/projects/team-docs/git").json()["git"]["hook_installed"] is True
    assert client.post("/api/projects/team-docs/git/pull").json()["pulled"] is True

    # 5. Update tracked branch via UI PATCH API.
    patched = client.patch("/api/projects/team-docs/sources/api", json={"branch": "develop"})
    assert patched.status_code == 200
    assert patched.json()["project"]["source_details"]["api"]["branch"] == "develop"
    assert vault_git_status(entry.vault_path)["has_uncommitted_changes"] is False
