from __future__ import annotations

import datetime as dt
import json
import subprocess
from pathlib import Path

from dusk.vault.audit import audit, build_refresh_queue

TODAY = dt.date.today().isoformat()


def _write_config(root: Path) -> None:
    path = root / "_meta" / "vault.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    config = {
        "root": {"files": ["Home.md"], "dirs": ["_meta", "source"]},
        "zones": {"systems": {}, "reference": {}, "work": {}},
    }
    path.write_text(json.dumps(config), encoding="utf-8")


def _write_page(path: Path, title: str, body: str, source_paths: str = "[app.py]") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"""---
type: system
created: 2026-08-01
updated: {TODAY}
source_repo: sample
source_paths: {source_paths}
last_validated_commit: PLACEHOLDER
ttl_days: 30
audit_assertions:
  - kind: file_contains
    path: app.py
    pattern: 'def main'
---

# {title}

{body}
""",
        encoding="utf-8",
    )


def _init_source(root: Path) -> str:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
    (root / "app.py").write_text("def main():\n    return 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "app.py"], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-qm", "initial"], check=True)
    return subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()


def test_detects_unreachable_pages_unresolved_links_and_root_strays(tmp_path: Path) -> None:
    _write_config(tmp_path)
    (tmp_path / "Home.md").write_text("# Home\n", encoding="utf-8")
    (tmp_path / "Loose Note.md").write_text("# Loose\n", encoding="utf-8")
    _write_page(tmp_path / "systems" / "sample.md", "Sample", "[[missing]]")

    findings = audit(tmp_path, graph_only=True)
    messages = [f.message for f in findings]
    assert "page is unreachable from Home.md" in messages
    assert "unresolved wikilink: [[missing]]" in messages
    assert any("not allowed in the vault root" in m for m in messages)


def test_source_drift_write_mode_and_refresh_queue(tmp_path: Path) -> None:
    source = tmp_path / "source"
    rev = _init_source(source)
    _write_config(tmp_path)
    (tmp_path / "Home.md").write_text("[[systems/sample]]\n", encoding="utf-8")
    page = tmp_path / "systems" / "sample.md"
    _write_page(page, "Sample", "")
    page.write_text(page.read_text(encoding="utf-8").replace("PLACEHOLDER", rev[:8]), encoding="utf-8")

    # Clean audit + --write normalizes cleanly.
    assert audit(tmp_path, roots={"sample": source}, write=True) == []

    # Uncommitted change triggers drift and populates refresh_queue.
    (source / "app.py").write_text("def main():\n    return 2\n", encoding="utf-8")
    queue = build_refresh_queue(tmp_path, roots={"sample": source})
    assert not queue["clean"]
    assert queue["queued_count"] == 1
    assert queue["queue"][0]["page"] == "systems/sample.md"
    assert "app.py" in queue["queue"][0]["changed_files"][0]

    # Full audit queues scoped_files.
    full_q = build_refresh_queue(tmp_path, roots={"sample": source}, full=True)
    assert full_q["queue"][0]["scoped_files"] == ["app.py"]
