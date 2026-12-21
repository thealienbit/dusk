from __future__ import annotations

import json
from pathlib import Path

import pytest

from dusk.core.vault import VaultError
from dusk.excalidraw.checker import DEFAULT_FS, DEFAULT_SP, DEFAULT_SS, check_layout
from dusk.excalidraw.exlib import Diagram
from dusk.excalidraw.reader import load_excalidraw_scene
from dusk.excalidraw.runner import build_diagrams, check_diagrams, discover_diagrams
from dusk.excalidraw.templates import columns_arch, er_schema, layered_arch, swimlane_flow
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


def test_high_level_templates_pass_layout_checks_without_overlaps() -> None:
    d = Diagram(sp=DEFAULT_SP, ss=DEFAULT_SS, fs=DEFAULT_FS)
    y = 0.0

    _, h1 = columns_arch(
        d,
        0,
        y,
        frame_id="F_cols",
        title="SYSTEM ARCHITECTURE",
        subtitle="Left-to-right column layout with auto-sizing and foundation.",
        columns=[
            {
                "title": "CLIENTS",
                "nodes": [
                    {"id": "term", "text": "Terminal CLI\ndusk init · audit", "fill": "yellow"},
                    {"id": "agent", "text": "AI Agent\nMCP stdio client", "fill": "violet", "shape": "ellipse"},
                ],
            },
            {
                "title": "CORE",
                "nodes": [
                    {"id": "engine", "text": "Vault & Audit Engine\n10 contract rules", "fill": "green", "sw": 2},
                ],
            },
            {
                "title": "STORAGE",
                "nodes": [
                    {"id": "vault", "text": "Markdown Vault\n~/.dusk/vaults/<proj>", "fill": "grey"},
                ],
            },
        ],
        edges=[
            {"src": "term", "dst": "engine", "label": "CLI"},
            {"src": "agent", "dst": "engine", "label": "MCP"},
            {"src": "engine", "dst": "vault", "label": "atomic I/O"},
        ],
        foundation={"id": "fnd", "text": "SHARED SUBSTRATE — stdlib parser · git provenance · vault.json"},
        legend_items=[("Client", "yellow", "rectangle", False), ("Engine", "green", "rectangle", False)],
    )
    y += h1 + 200

    _, h2 = layered_arch(
        d,
        0,
        y,
        frame_id="F_layers",
        title="LAYERED ARCHITECTURE",
        subtitle="Top-to-bottom layers with cross-cutting rail.",
        layers=[
            {
                "label": "INTERFACE",
                "nodes": [
                    {"id": "l_cli", "text": "CLI", "fill": "blue"},
                    {"id": "l_mcp", "text": "MCP Server", "fill": "blue"},
                    {"id": "l_ui", "text": "Web UI", "fill": "blue"},
                ],
            },
            {
                "label": "CORE",
                "nodes": [
                    {"id": "l_vault", "text": "Vault Engine", "fill": "green"},
                    {"id": "l_audit", "text": "Drift Auditor", "fill": "green"},
                ],
            },
        ],
        edges=[
            {"src": "l_cli", "dst": "l_vault"},
            {"src": "l_mcp", "dst": "l_audit"},
        ],
        side_rail={
            "label": "REGISTRY",
            "nodes": [{"id": "l_reg", "text": "~/.dusk/registry.json", "fill": "grey"}],
        },
    )
    y += h2 + 200

    _, h3 = swimlane_flow(
        d,
        0,
        y,
        frame_id="F_flow",
        title="REFRESH WORKFLOW",
        subtitle="Commit -> audit -> refresh -> verify.",
        lanes=[
            {
                "id": "dev",
                "label": "DEVELOPER",
                "steps": [
                    {"id": "sw1", "col": 0, "text": "Commit code to main", "fill": "yellow"},
                    {"id": "sw4", "col": 3, "text": "Review doc update", "fill": "orange"},
                ],
            },
            {
                "id": "dusk",
                "label": "DUSK ENGINE",
                "steps": [
                    {"id": "sw2", "col": 1, "text": "refresh_queue() detects drift", "fill": "green"},
                    {"id": "sw3", "col": 2, "text": "Agent updates systems/ & SHA", "fill": "blue"},
                ],
            },
        ],
        edges=[
            {"src": "sw1", "dst": "sw2", "label": "post-commit"},
            {"src": "sw2", "dst": "sw3"},
            {"src": "sw3", "dst": "sw4"},
        ],
    )
    y += h3 + 200

    er_schema(
        d,
        0,
        y,
        frame_id="F_er",
        title="DATA MODEL",
        subtitle="Registry and vault entities.",
        tables=[
            {"id": "t_proj", "name": "ProjectEntry", "fill": "blue", "fields": ["PK slug: str", "vault_path: Path", "sources: dict"]},
            {"id": "t_page", "name": "Page", "fill": "green", "fields": ["PK relative_path: str", "type: str", "frontmatter: dict"]},
            {"id": "t_find", "name": "Finding", "fill": "orange", "fields": ["level: error | drift", "FK page: str", "message: str"]},
        ],
        relations=[
            {"src": "t_proj", "dst": "t_page", "label": "1:N pages"},
            {"src": "t_page", "dst": "t_find", "label": "0:N findings"},
        ],
    )

    assert check_layout(d) == []
    assert d.grown == []
    assert len(d.els) > 40


def test_template_module_builds_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    res = init_project(Registry(), name="tmpl-proj", init_git=False, auto_detect_source=False)
    vault_root = res.project.vault_path
    d_dir = vault_root / "_meta" / "diagrams"
    (d_dir / "sys_arch.py").write_text(
        """import sys
from dusk.excalidraw import columns_arch

W, H = 1800, 900

def build(d, ox, oy):
    columns_arch(
        d, ox, oy,
        frame_id="F_sys",
        title="APP ARCHITECTURE",
        columns=[
            {"title": "IN", "nodes": [{"id": "a", "text": "Client", "fill": "yellow"}]},
            {"title": "OUT", "nodes": [{"id": "b", "text": "Service", "fill": "blue"}]},
        ],
        edges=[{"src": "a", "dst": "b", "label": "HTTP"}],
        mod=sys.modules[__name__],
    )
""",
        encoding="utf-8",
    )
    (d_dir / "diagrams.json").write_text(json.dumps({"system": ["sys_arch"]}), encoding="utf-8")

    checked = check_diagrams(vault_root)
    assert checked["ok"]
    built = build_diagrams(vault_root)
    assert built["built"][0]["path"] == "Excalidraw/system.excalidraw.md"

