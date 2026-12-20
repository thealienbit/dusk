from __future__ import annotations

import json
from pathlib import Path

import pytest

from dusk.core.vault import VaultError
from dusk.excalidraw.exlib import Diagram
from dusk.excalidraw.reader import load_excalidraw_scene
from dusk.excalidraw.runner import build_diagrams, check_diagrams, discover_diagrams
from dusk.registry import Registry
from dusk.scaffold import init_project


def _write_sample_module(diagrams_dir: Path, overlap: bool = False) -> None:
    second_x = 120 if overlap else 420
    (diagrams_dir / "arch.py").write_text(
        f"""
W, H = 1400, 600

def build(d, ox, oy, F="F_arch"):
    d.frame(F, ox, oy, W, H, "Architecture")
    d.box("api", ox + 60, oy + 120, 260, 120, "API Gateway", fill="blue", frame=F)
    d.box("db", ox + {second_x}, oy + 120, 260, 120, "Postgres DB", fill="green", frame=F)
    d.arrow("api", "db", label="SQL", frame=F)
""",
        encoding="utf-8",
    )
    (diagrams_dir / "diagrams.json").write_text(
        json.dumps({"architecture": ["arch"]}, indent=2),
        encoding="utf-8",
    )


def test_excalidraw_discover_check_build_and_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    res = init_project(Registry(), name="viz", init_git=False, auto_detect_source=False)
    vault_root = res.project.vault_path
    diagrams_dir = vault_root / "_meta" / "diagrams"

    _write_sample_module(diagrams_dir, overlap=False)

    info = discover_diagrams(vault_root)
    assert info["drawings"] == {"architecture": ["arch"]}

    checked = check_diagrams(vault_root)
    assert checked["ok"]
    assert checked["results"]["architecture"]["problems"] == []

    built = build_diagrams(vault_root)
    assert built["built"][0]["path"] == "Excalidraw/architecture.excalidraw.md"

    scene = load_excalidraw_scene(vault_root / "Excalidraw" / "architecture.excalidraw.md")
    assert scene["type"] == "excalidraw"
    assert len(scene["elements"]) > 0

    # Deterministic rebuild produces identical element IDs.
    first_ids = [e["id"] for e in scene["elements"]]
    build_diagrams(vault_root)
    second_ids = [
        e["id"] for e in load_excalidraw_scene(vault_root / "Excalidraw" / "architecture.excalidraw.md")["elements"]
    ]
    assert first_ids == second_ids


def test_excalidraw_refuses_overlapping_boxes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    res = init_project(Registry(), name="viz-bad", init_git=False, auto_detect_source=False)
    vault_root = res.project.vault_path
    _write_sample_module(vault_root / "_meta" / "diagrams", overlap=True)

    checked = check_diagrams(vault_root)
    assert not checked["ok"]
    assert checked["results"]["architecture"]["problems"][0]["kind"] == "overlap"

    with pytest.raises(VaultError, match="layout problems"):
        build_diagrams(vault_root)


def test_diagram_direct_primitives() -> None:
    d = Diagram()
    d.frame("f1", 0, 0, 800, 400, "Demo")
    d.box("a", 40, 40, 200, 100, "Start", frame="f1")
    d.box("b", 340, 40, 200, 100, "Finish", frame="f1")
    d.arrow("a", "b", label="next", frame="f1")
    md = d.render_md()
    assert "# Excalidraw Data" in md
    assert "```json" in md
