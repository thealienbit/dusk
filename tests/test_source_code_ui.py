"""Tests for read-only Source Code browser, git diff reader, and repo watcher."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app
from dusk.ui.source_code import repo_revision


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "dev@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Dev"], check=True)
    (repo / ".gitignore").write_text("ignored.log\n", encoding="utf-8")
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
    (repo / "src" / "remove_me.txt").write_text("bye\n", encoding="utf-8")
    (repo / "bin.dat").write_bytes(b"\x00\x01\x02\x03")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "initial"], check=True)


def test_source_code_tree_files_read_and_traversal_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    repo = tmp_path / "backend"
    _init_git_repo(repo)
    (repo / "ignored.log").write_text("secret\n", encoding="utf-8")

    init_project(reg, name="demo", sources={"backend": repo}, init_git=False, auto_detect_source=False)
    app = create_app(registry=reg)

    with TestClient(app) as client:
        tree_res = client.get("/api/projects/demo/sources/backend/tree")
        assert tree_res.status_code == 200
        names = [e["name"] for e in tree_res.json()["entries"]]
        assert "src" in names
        assert "ignored.log" not in names  # respects .gitignore

        sub_res = client.get("/api/projects/demo/sources/backend/tree", params={"dir": "src"})
        assert sub_res.status_code == 200
        sub_names = [e["name"] for e in sub_res.json()["entries"]]
        assert "app.py" in sub_names

        search_res = client.get("/api/projects/demo/sources/backend/files", params={"q": "app"})
        assert search_res.status_code == 200
        assert any(f["path"] == "src/app.py" for f in search_res.json()["files"])

        file_res = client.get("/api/projects/demo/sources/backend/file", params={"path": "src/app.py"})
        assert file_res.status_code == 200
        body = file_res.json()
        assert body["language"] == "python"
        assert "def greet" in body["content"]
        assert body["binary"] is False

        bin_res = client.get("/api/projects/demo/sources/backend/file", params={"path": "bin.dat"})
        assert bin_res.status_code == 200
        assert bin_res.json()["binary"] is True

        # Path traversal must be rejected
        escape_res = client.get("/api/projects/demo/sources/backend/file", params={"path": "../dusk-home/registry.json"})
        assert escape_res.status_code == 404


def test_source_code_git_changes_diffs_and_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    repo = tmp_path / "backend"
    _init_git_repo(repo)
    init_project(reg, name="demo", sources={"backend": repo}, init_git=False, auto_detect_source=False)

    rev_clean = repo_revision(repo)

    # Simulate AI agent making edits: modify app.py, add new_feature.ts, delete remove_me.txt
    (repo / "src" / "app.py").write_text("def greet(name='world'):\n    return f'hello {name}'\n", encoding="utf-8")
    (repo / "src" / "new_feature.ts").write_text("export const x = 42;\n", encoding="utf-8")
    (repo / "src" / "remove_me.txt").unlink()

    rev_dirty = repo_revision(repo)
    assert rev_dirty != rev_clean

    app = create_app(registry=reg)
    with TestClient(app) as client:
        ch_res = client.get("/api/projects/demo/sources/backend/changes")
        assert ch_res.status_code == 200
        ch = ch_res.json()
        assert ch["is_git_repo"] is True
        assert ch["branch"] == "main"
        by_path = {c["path"]: c for c in ch["changes"]}
        assert by_path["src/app.py"]["status"] == "M"
        assert by_path["src/new_feature.ts"]["status"] == "U"
        assert by_path["src/remove_me.txt"]["status"] == "D"

        diff_m = client.get("/api/projects/demo/sources/backend/diff", params={"path": "src/app.py"}).json()
        assert diff_m["status"] == "M"
        assert diff_m["language"] == "python"
        assert "def greet():" in diff_m["original"]
        assert "def greet(name='world'):" in diff_m["modified"]

        diff_u = client.get("/api/projects/demo/sources/backend/diff", params={"path": "src/new_feature.ts"}).json()
        assert diff_u["status"] == "A"
        assert diff_u["original"] == ""
        assert "export const x = 42;" in diff_u["modified"]

        diff_d = client.get("/api/projects/demo/sources/backend/diff", params={"path": "src/remove_me.txt"}).json()
        assert diff_d["status"] == "D"
        assert diff_d["original"] == "bye\n"
        assert diff_d["modified"] == ""


def test_git_worktrees_discovery_code_review_and_terminal_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    repo = tmp_path / "backend"
    _init_git_repo(repo)

    # Create a linked git worktree on a separate feature branch
    wt_dir = tmp_path / "backend-payments"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-q", "-b", "feat/payments", str(wt_dir)],
        check=True,
    )
    # Commit one change on feat/payments and make one uncommitted edit
    (wt_dir / "src" / "payments.py").write_text("def charge():\n    return 100\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(wt_dir), "add", "src/payments.py"], check=True)
    subprocess.run(["git", "-C", str(wt_dir), "commit", "-qm", "add payments"], check=True)
    (wt_dir / "src" / "app.py").write_text("def greet():\n    return 'payments'\n", encoding="utf-8")

    init_project(reg, name="demo", sources={"backend": repo}, init_git=False, auto_detect_source=False)
    app = create_app(registry=reg)

    with TestClient(app) as client:
        # 1. Worktree discovery lists both main and feat/payments
        wt_res = client.get("/api/projects/demo/worktrees")
        assert wt_res.status_code == 200
        wts = wt_res.json()["repos"]["backend"]
        assert len(wts) == 2
        branches = {w["branch"] for w in wts}
        assert branches == {"main", "feat/payments"}
        wt_entry = next(w for w in wts if w["branch"] == "feat/payments")
        wt_path = wt_entry["path"]

        # 2. Main checkout stays clean while feat/payments shows both HEAD and vs-tracked diffs
        main_changes = client.get("/api/projects/demo/sources/backend/changes").json()
        assert main_changes["changes"] == []

        wt_head_changes = client.get(
            "/api/projects/demo/sources/backend/changes",
            params={"base": "HEAD", "worktree": wt_path},
        ).json()
        assert wt_head_changes["branch"] == "feat/payments"
        assert [c["path"] for c in wt_head_changes["changes"]] == ["src/app.py"]

        wt_tracked_changes = client.get(
            "/api/projects/demo/sources/backend/changes",
            params={"base": "tracked", "worktree": wt_path},
        ).json()
        tracked_paths = {c["path"] for c in wt_tracked_changes["changes"]}
        assert tracked_paths == {"src/app.py", "src/payments.py"}

        # 3. Reading files & diffs from the linked worktree works
        wt_file = client.get(
            "/api/projects/demo/sources/backend/file",
            params={"path": "src/payments.py", "worktree": wt_path},
        )
        assert wt_file.status_code == 200
        assert "def charge" in wt_file.json()["content"]

        # 4. Rejects arbitrary non-worktree directory
        bad_wt = client.get(
            "/api/projects/demo/sources/backend/changes",
            params={"worktree": str(tmp_path)},
        )
        assert bad_wt.status_code == 400

        # 5. Terminal can launch directly inside the linked git worktree
        term_res = client.post(
            "/api/projects/demo/terminals",
            json={"preset": "shell", "cwd": wt_path},
        )
        assert term_res.status_code == 200, term_res.text
        sess = term_res.json()["session"]
        assert Path(sess["cwd"]).resolve() == wt_dir.resolve()
        assert sess["cwd_label"] == "backend:feat/payments"
        client.delete(f"/api/projects/demo/terminals/{sess['id']}")

        # 6. Registering a linked git worktree as a source repo is refused (must add main repo)
        add_wt_src = client.post(
            "/api/projects/demo/sources",
            json={"name": "payments-wt", "path": wt_path},
        )
        assert add_wt_src.status_code == 400
        assert "linked git worktree" in add_wt_src.json()["detail"]
        assert str(repo.resolve()) in add_wt_src.json()["detail"]

        new_proj_wt = client.post(
            "/api/projects",
            json={"name": "wt-proj", "sources": [{"path": wt_path}], "init_git": False},
        )
        assert new_proj_wt.status_code == 400
        assert "linked git worktree" in new_proj_wt.json()["detail"]

        # 7. Registry.match_path still resolves a linked worktree back to its parent project
        matched = reg.match_path(wt_dir)
        assert matched is not None and matched.slug == "demo"

        # 8. Local git repo discovery returns only main repositories (skipping linked worktrees)
        from dusk.core.worktrees import discover_local_git_repos

        discovered = discover_local_git_repos(root=tmp_path, use_cache=False)
        discovered_paths = [Path(r["path"]).resolve() for r in discovered]
        assert repo.resolve() in discovered_paths
        assert wt_dir.resolve() not in discovered_paths
        repo_item = next(r for r in discovered if Path(r["path"]).resolve() == repo.resolve())
        assert repo_item["worktree_count"] == 2
        assert repo_item["default_branch"] == "main"


def test_file_line_changes_and_worktree_runtime_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    repo = tmp_path / "app-repo"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "main.py").write_text("line1\nline2\nline3\nline4\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "add main.py"], check=True)

    # Create a linked worktree on a feature branch
    wt_dir = tmp_path / "app-wt-feat"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-q", "-b", "feat/runtime-default", str(wt_dir)],
        check=True,
    )

    # Modify main.py in linked worktree: modify line 2, delete line 4, add line 5
    (wt_dir / "main.py").write_text("line1\nline2_edited\nline3\nline5_added\n", encoding="utf-8")
    # Add a brand new untracked file
    (wt_dir / "brand_new.py").write_text("a = 1\nb = 2\n", encoding="utf-8")

    reg = Registry()
    init_project(
        reg,
        name="demo",
        sources={"app": repo},
        init_git=False,
        auto_detect_source=False,
    )
    entry = reg.get("demo")

    # Write a minimal runtime.yaml referencing the `app` repo
    manifest_file = entry.vault_path / "_meta" / "runtime.yaml"
    manifest_file.parent.mkdir(parents=True, exist_ok=True)
    manifest_file.write_text(
        "version: 1\n"
        "services:\n"
        "  web:\n"
        "    source: app\n"
        "    command: python3 -c 'import time; time.sleep(60)'\n",
        encoding="utf-8",
    )

    app = create_app(registry=reg)
    with TestClient(app) as client:
        # 1. File endpoint returns accurate git gutter line_changes
        file_res = client.get(
            "/api/projects/demo/sources/app/file",
            params={"path": "main.py", "worktree": str(wt_dir.resolve())},
        )
        assert file_res.status_code == 200
        lc = file_res.json()["line_changes"]
        assert 2 in lc["modified"]
        assert 4 in lc["modified"]

        new_res = client.get(
            "/api/projects/demo/sources/app/file",
            params={"path": "brand_new.py", "worktree": str(wt_dir.resolve())},
        )
        assert new_res.status_code == 200
        assert new_res.json()["line_changes"]["added"] == [1, 2]

        # 2. When nothing is running in runtime, default worktree is the repo's tracked branch (main)
        wt_idle = client.get("/api/projects/demo/worktrees").json()
        assert wt_idle["defaults"]["app"]["reason"] == "tracked_branch"
        assert Path(wt_idle["defaults"]["app"]["path"]).resolve() == repo.resolve()
        assert all(not w["is_runtime_active"] for w in wt_idle["repos"]["app"])

        # 3. Simulate a live running runtime service on the linked worktree -> default switches to it
        from dusk.runtime.state import service_pid_path
        from dusk.runtime.worktrees import _record_worktree
        import os

        _record_worktree("demo", "web", wt_dir.resolve())
        service_pid_path("demo", "web").write_text(str(os.getpid()), encoding="utf-8")

        wt_live = client.get("/api/projects/demo/worktrees").json()
        assert wt_live["defaults"]["app"]["reason"] == "runtime"
        assert Path(wt_live["defaults"]["app"]["path"]).resolve() == wt_dir.resolve()
        active_items = [w for w in wt_live["repos"]["app"] if w["is_runtime_active"]]
        assert len(active_items) == 1
        assert Path(active_items[0]["path"]).resolve() == wt_dir.resolve()


