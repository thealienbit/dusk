from __future__ import annotations

import datetime as dt
import subprocess
from pathlib import Path

import pytest
import yaml

from dusk.common.errors import DuskError
from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.vault.vault import Vault

TODAY = dt.date(2026, 10, 6)


@pytest.fixture
def vault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Vault:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    reg = Registry()
    res = init_project(
        reg,
        name="demo",
        areas=["platform", "worker"],
        init_git=False,
        auto_detect_source=False,
    )
    v = res.project.open_vault()
    v.today = lambda: TODAY
    return v


def test_create_places_pages_by_type_and_cleans_template_hints(vault: Vault) -> None:
    epic = vault.create("epic", "AP Posting Issues")
    assert epic["path"] == "work/ap-posting-issues/ap-posting-issues.md"

    task1 = vault.create("task", "Fix tax calculation", epic="ap-posting-issues")
    assert task1["path"] == "work/ap-posting-issues/tasks/01-fix-tax-calculation.md"

    task2 = vault.create("task", "Show pending advances", epic="ap-posting-issues")
    assert task2["path"] == "work/ap-posting-issues/tasks/02-show-pending-advances.md"

    page = (vault.root / task1["path"]).read_text(encoding="utf-8")
    assert "epic: ap-posting-issues\n" in page
    assert f"created: {TODAY}\n" in page
    assert "# Task: Fix tax calculation\n" in page
    assert "#" not in page.split("---")[1]

    note = vault.create("note", "Sandbox E2E findings")
    assert note["path"] == "work/_inbox/sandbox-e2e-findings.md"
    assert "Save as" not in (vault.root / note["path"]).read_text(encoding="utf-8")


def test_create_strips_dates_from_titles_and_enforces_destinations(vault: Vault) -> None:
    vault.create("epic", "Billing")
    spec = vault.create("spec", "2026-09-30 Billing engine design", epic="billing")
    assert spec["path"] == "work/billing/design/billing-engine-design.md"

    bad_cases = [
        ("note", "Loose.md", "vault root"),
        ("note", "archive/x/note.md", "frozen"),
        ("note", "inbox/note.md", "not a zone"),
        ("reference", "reference/2026-10-01-thing.md", "no date"),
        ("system", "systems/nowhere/page.md", "not a systems area"),
        ("system", "systems/platform/workflows/deeper/page.md", "systems/<area>"),
    ]
    for ptype, path, pattern in bad_cases:
        with pytest.raises(DuskError, match=pattern):
            vault.create(ptype, "Thing", path=path)

    with pytest.raises(DuskError, match="does not accept type"):
        vault.create("task", "Thing", path="reference/thing.md")

    vault.validate_destination("systems/platform/workflows/ap-invoice.md", "system")

    with pytest.raises(DuskError, match="create the epic first"):
        vault.create("spec", "Thing", epic="missing-epic")


def test_create_rejects_missing_required_and_bad_vocabulary(vault: Vault) -> None:
    with pytest.raises(DuskError, match="provenance"):
        vault.create("decision", "Use one lane", frontmatter={"source_repo": "cross-cutting"})

    created = vault.create(
        "decision",
        "Use one lane",
        frontmatter={"source_repo": "cross-cutting", "provenance": "session abc"},
    )
    assert created["path"] == "decisions/use-one-lane.md"

    vault.create("epic", "Core")
    with pytest.raises(DuskError, match="status 'doing'"):
        vault.create("task", "Bad status", epic="core", frontmatter={"status": "doing"})


def test_create_writes_audit_assertions_the_parser_reads_back(vault: Vault) -> None:
    assertions = [
        {"kind": "path_exists", "path": "backend/app"},
        {"kind": "file_contains", "path": "a.py", "pattern": r'@router\.post\("/upload"\)  # x: y'},
        {"kind": "file_contains", "path": "b.py", "pattern": "name = 'demo'"},
        {"kind": "file_contains", "path": "c.py", "pattern": "true"},
    ]
    frontmatter = {
        "source_repo": "cross-cutting",
        "source_paths": ["backend/app"],
        "last_validated_commit": "abc1234",
        "ttl_days": 30,
        "audit_assertions": assertions,
    }
    page = vault.create("system", "Agent gateway", area="platform", frontmatter=frontmatter)

    assert vault.read(page["path"])["audit_assertions"] == assertions
    text = (vault.root / page["path"]).read_text(encoding="utf-8")
    assert "path/to/file" not in text
    assert yaml.safe_load(text.split("---\n")[1])["audit_assertions"] == assertions

    frontmatter["audit_assertions"] = [{"kind": "file_contains", "path": "a.py", "pattern": "['\"]x"}]
    with pytest.raises(DuskError, match="mixes quotes"):
        vault.create("system", "Mixed quotes", area="platform", frontmatter=frontmatter)


def test_update_ops_atomic_hash_and_append_only_decisions(vault: Vault) -> None:
    vault.create("epic", "Core")
    path = vault.create("task", "Guard catch-up", epic="core")["path"]
    vault.today = lambda: TODAY + dt.timedelta(days=1)

    res = vault.update(
        path,
        [
            {"op": "set_frontmatter", "field": "status", "value": "active"},
            {"op": "replace_section", "heading": "Goal", "content": "Warn before skipping catch-up."},
            {"op": "append_section", "heading": "Acceptance Criteria", "content": "- [ ] warning shown"},
        ],
    )
    assert res["changed"]
    page = (vault.root / path).read_text(encoding="utf-8")
    assert "status: active\n" in page
    assert f"updated: {TODAY + dt.timedelta(days=1)}\n" in page
    assert "## Goal\n\nWarn before skipping catch-up.\n" in page
    assert "- [ ] warning shown" in page

    before = page
    with pytest.raises(DuskError, match="found 0 times"):
        vault.update(
            path,
            [
                {"op": "set_frontmatter", "field": "status", "value": "done"},
                {"op": "replace_text", "old": "does not exist", "new": "x"},
            ],
        )
    assert (vault.root / path).read_text(encoding="utf-8") == before

    with pytest.raises(DuskError, match="changed since it was read"):
        vault.update(path, [{"op": "append", "content": "x"}], expected_hash="stale")

    dec = vault.create(
        "decision",
        "Single truth",
        frontmatter={"source_repo": "cross-cutting", "provenance": "session 1"},
    )["path"]
    with pytest.raises(DuskError, match="append-only"):
        vault.update(dec, [{"op": "append", "content": "edit"}])
    vault.update(dec, [{"op": "set_frontmatter", "field": "superseded_by", "value": "[[new-dec]]"}])
    dec_text = (vault.root / dec).read_text(encoding="utf-8")
    assert "> Superseded by [[new-dec]]." in dec_text


def test_pushed_links_archive_freeze_and_commit_verification(vault: Vault, tmp_path: Path) -> None:
    vault.create("epic", "Core")
    with pytest.raises(DuskError, match="may not link into work/"):
        vault.update("reference/overview.md", [{"op": "append", "content": "[[core]]"}])

    (vault.root / "archive" / "old").mkdir(parents=True)
    (vault.root / "archive" / "old" / "page.md").write_text("# Old\n", encoding="utf-8")
    with pytest.raises(DuskError, match="frozen"):
        vault.update("archive/old/page.md", [{"op": "append", "content": "x"}])

    source = tmp_path / "sample-repo"
    source.mkdir()
    subprocess.run(["git", "init", "-q", str(source)], check=True)
    subprocess.run(
        ["git", "-C", str(source), "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q", "--allow-empty", "-m", "init"],
        check=True,
    )
    rev = subprocess.check_output(["git", "-C", str(source), "rev-parse", "--short", "HEAD"], text=True).strip()
    vault.sources = {"sample": source}
    ref = vault.create(
        "reference",
        "Sample lookup",
        frontmatter={"source_repo": "sample", "source_paths": ["README.md"], "last_validated_commit": ""},
    )["path"]
    with pytest.raises(DuskError, match="is not a commit"):
        vault.update(ref, [{"op": "set_frontmatter", "field": "last_validated_commit", "value": "deadbeef"}])
    assert vault.update(ref, [{"op": "set_frontmatter", "field": "last_validated_commit", "value": rev}])["changed"]


def test_move_rewrites_links_and_archives_finished_epic(vault: Vault) -> None:
    manifest = vault.create("epic", "Billing")["path"]
    note = vault.create("note", "Findings", epic="billing")["path"]
    vault.update(manifest, [{"op": "append", "content": "See [[work/billing/notes/findings#Outcome]]."}])

    with pytest.raises(DuskError, match="finish the epic first"):
        vault.move("work/billing", "archive")

    vault.update(manifest, [{"op": "set_frontmatter", "field": "status", "value": "done"}])
    archived = vault.move("work/billing", "archive")
    assert archived["path"] == "archive/billing"
    assert (vault.root / "archive" / "billing" / "notes" / "findings.md").is_file()
    archived_manifest = (vault.root / "archive" / "billing" / "billing.md").read_text(encoding="utf-8")
    assert "[[archive/billing/notes/findings#Outcome]]" in archived_manifest


def test_read_search_query_links_and_traversal_guard(vault: Vault) -> None:
    manifest = vault.create("epic", "Billing")["path"]
    task = vault.create("task", "Guard catch-up", epic="billing")["path"]
    vault.update(manifest, [{"op": "append", "content": "Tasks: [[01-guard-catch-up]]"}])

    assert vault.read(manifest, section="Goal")["content"].startswith("## Goal")
    assert task in vault.read(manifest)["links"]
    assert vault.search("catch-up", zone="work")["hits"][0]["path"] == task
    rows = vault.query(where=[{"field": "status", "op": "eq", "value": "backlog"}], page_type="task")["rows"]
    assert [r["path"] for r in rows] == [task]
    assert {"from": manifest, "to": task} in vault.links(task, direction="back")["edges"]

    for bad in ("../outside.md", "/etc/passwd", ".git/config"):
        with pytest.raises(DuskError):
            vault.read(bad)
