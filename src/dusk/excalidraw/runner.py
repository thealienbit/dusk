"""Vault-level Excalidraw diagram discovery, checking, building, and headless rendering."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from dusk.core.parser import load_config
from dusk.core.vault import VaultError
from dusk.excalidraw.checker import DEFAULT_FS, build_diagram, check_layout


RENDER_HTML = Path(__file__).resolve().parent / "render.html"


def diagram_paths(vault_root: Path) -> tuple[Path, Path, Path]:
    """Return (diagrams_dir, output_dir, manifest_path) from _meta/vault.json (with defaults)."""
    config = load_config(vault_root)
    dcfg = config.get("diagrams") or {}
    diagrams_dir = vault_root / dcfg.get("dir", "_meta/diagrams")
    output_dir = vault_root / dcfg.get("output_dir", "Excalidraw")
    manifest_path = vault_root / dcfg.get("manifest", "_meta/diagrams/diagrams.json")
    return diagrams_dir, output_dir, manifest_path


def discover_diagrams(vault_root: Path) -> dict[str, Any]:
    """Discover drawing definitions from diagrams.json plus standalone .py modules."""
    diagrams_dir, output_dir, manifest_path = diagram_paths(vault_root)
    drawings: dict[str, list[str]] = {}
    if manifest_path.is_file():
        try:
            raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        except ValueError as error:
            raise VaultError(f"invalid diagrams manifest {manifest_path}: {error}") from error
        if not isinstance(raw, dict):
            raise VaultError(f"diagrams manifest {manifest_path} must be a JSON object")
        for name, mods in raw.items():
            if isinstance(mods, list) and all(isinstance(m, str) for m in mods):
                drawings[name] = mods

    modules: list[str] = []
    if diagrams_dir.is_dir():
        modules = sorted(
            p.stem
            for p in diagrams_dir.glob("*.py")
            if not p.name.startswith("_") and p.stem not in {"build", "check", "exlib"}
        )
        # If no manifest entries exist, treat each module as its own single-frame drawing.
        if not drawings:
            for mod in modules:
                drawings[mod] = [mod]

    existing_outputs = (
        sorted(p.relative_to(vault_root).as_posix() for p in output_dir.glob("*.excalidraw.md"))
        if output_dir.is_dir()
        else []
    )
    return {
        "diagrams_dir": diagrams_dir.relative_to(vault_root).as_posix(),
        "output_dir": output_dir.relative_to(vault_root).as_posix(),
        "drawings": drawings,
        "modules": modules,
        "outputs": existing_outputs,
    }


def check_diagrams(
    vault_root: Path,
    name: str | None = None,
    modules: list[str] | None = None,
    font_scale: float = DEFAULT_FS,
) -> dict[str, Any]:
    """Run layout validation on one drawing, explicit modules, or all drawings."""
    diagrams_dir, _, _ = diagram_paths(vault_root)
    info = discover_diagrams(vault_root)
    if modules:
        targets = {"custom": modules}
    elif name:
        if name in info["drawings"]:
            targets = {name: info["drawings"][name]}
        elif name in info["modules"]:
            targets = {name: [name]}
        else:
            raise VaultError(
                f"unknown diagram or module {name!r}; available drawings: {sorted(info['drawings'])}"
            )
    else:
        targets = info["drawings"]

    results: dict[str, Any] = {}
    all_ok = True
    for drawing_name, mod_list in targets.items():
        d = build_diagram(diagrams_dir, mod_list, fs=font_scale)
        problems = [p.to_dict() for p in check_layout(d)]
        if problems:
            all_ok = False
        results[drawing_name] = {
            "modules": mod_list,
            "element_count": len(d.els),
            "grown": [{"name": n, "requested": r, "actual": a} for n, r, a in d.grown],
            "problems": problems,
            "ok": not problems,
        }
    return {"ok": all_ok, "results": results}


def build_diagrams(
    vault_root: Path,
    name: str | None = None,
    font_scale: float = DEFAULT_FS,
) -> dict[str, Any]:
    """Build one or all `.excalidraw.md` files into the vault output dir; refuses on layout problems."""
    diagrams_dir, output_dir, _ = diagram_paths(vault_root)
    info = discover_diagrams(vault_root)
    if name:
        if name in info["drawings"]:
            targets = {name: info["drawings"][name]}
        elif name in info["modules"]:
            targets = {name: [name]}
        else:
            raise VaultError(
                f"unknown diagram or module {name!r}; available drawings: {sorted(info['drawings'])}"
            )
    else:
        targets = info["drawings"]

    if not targets:
        raise VaultError(
            f"no diagrams found in {diagrams_dir}; the diagram_guide MCP tool explains how to write one"
        )

    built: list[dict[str, Any]] = []
    for drawing_name, mod_list in targets.items():
        d = build_diagram(diagrams_dir, mod_list, fs=font_scale)
        problems = check_layout(d)
        if problems:
            raise VaultError(
                f"{drawing_name}: not written due to layout problems: "
                + ", ".join(f"{p.kind}({p.element}, {p.other})" for p in problems)
            )
        out_path = output_dir / f"{drawing_name}.excalidraw.md"
        d.write_md(out_path)
        built.append(
            {
                "name": drawing_name,
                "path": out_path.relative_to(vault_root).as_posix(),
                "elements": len(d.els),
                "grown": len(d.grown),
            }
        )
    return {"built": built}


def find_chrome() -> str | None:
    env = os.environ.get("CHROME_PATH")
    if env and Path(env).exists():
        return env
    mac_chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if mac_chrome.exists():
        return str(mac_chrome)
    for binary in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(binary)
        if found:
            return found
    return None


def render_diagram(
    vault_root: Path,
    target: str,
    out_path: Path | None = None,
    width: int = 2400,
    height: int = 1600,
    font_scale: float = DEFAULT_FS,
) -> dict[str, Any]:
    """Render a diagram drawing or single frame module to PNG using headless Chrome/Chromium."""
    chrome = find_chrome()
    if chrome is None:
        raise VaultError(
            "headless Chrome/Chromium not found; install Google Chrome or set CHROME_PATH"
        )
    diagrams_dir, _, _ = diagram_paths(vault_root)
    info = discover_diagrams(vault_root)
    if target in info["drawings"]:
        mod_list = info["drawings"][target]
    elif target in info["modules"]:
        mod_list = [target]
    else:
        raise VaultError(f"unknown diagram or module {target!r}")

    d = build_diagram(diagrams_dir, mod_list, fs=font_scale)
    problems = [p.to_dict() for p in check_layout(d)]

    final_out = (
        out_path.expanduser().resolve()
        if out_path is not None
        else Path(tempfile.gettempdir()) / f"dusk-diagram-{target}.png"
    )
    final_out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="dusk-excalidraw-") as tmpdir:
        tmp = Path(tmpdir)
        shutil.copyfile(RENDER_HTML, tmp / "render.html")
        (tmp / "scene.js").write_text("SCENE=" + json.dumps(d.scene()), encoding="utf-8")
        proc = subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--virtual-time-budget=20000",
                f"--window-size={width},{height}",
                f"--screenshot={final_out}",
                "--allow-file-access-from-files",
                f"file://{tmp / 'render.html'}",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 or not final_out.exists():
            raise VaultError(f"headless Chrome render failed: {proc.stderr.strip() or proc.stdout.strip()}")

    return {
        "target": target,
        "modules": mod_list,
        "output_path": str(final_out),
        "width": width,
        "height": height,
        "element_count": len(d.els),
        "problems": problems,
    }
