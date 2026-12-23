"""Wikilink matching rules shared by the vault engine, auditor, MCP server and web UI."""

from __future__ import annotations

from pathlib import Path

import pytest

from dusk.vault.parser import Page, link_targets, resolve_link


def make_page(relative_path: str, text: str = "") -> Page:
    return Page(Path("/vault") / relative_path, relative_path, text, {}, [])


PAGES = [
    make_page("Home.md"),
    make_page("systems/core/engine.md"),
    make_page("systems/core/shared.md"),
    make_page("systems/web/shared.md"),
    make_page("reference/shared.md"),
    make_page("shared-root.md"),
    make_page("reference/shared-root.md"),
    make_page("systems/reference/only-nested.md"),
    make_page("reference/only-nested.md"),
    make_page("Excalidraw/flow.excalidraw.md"),
]


@pytest.mark.parametrize(
    ("target", "source", "expected"),
    [
        # Full path, with or without the suffix and surrounding spaces
        ("systems/core/engine", "Home.md", "systems/core/engine.md"),
        ("systems/core/engine.md", "Home.md", "systems/core/engine.md"),
        ("  systems/core/engine ", "Home.md", "systems/core/engine.md"),
        # Unique file name from anywhere, even behind a folder that does not exist
        ("engine", "reference/shared.md", "systems/core/engine.md"),
        ("old/folder/engine", "Home.md", "systems/core/engine.md"),
        ("flow.excalidraw", "Home.md", "Excalidraw/flow.excalidraw.md"),
        # A shared file name resolves only next to the source page
        ("shared", "systems/core/engine.md", "systems/core/shared.md"),
        ("shared", "systems/web/shared.md", "systems/web/shared.md"),
        ("shared", "Home.md", None),
        # A full path wins over a page relative to the source, and over a file name
        ("reference/only-nested", "systems/core.md", "reference/only-nested.md"),
        ("shared-root", "reference/shared.md", "shared-root.md"),
        # Relative segments are compared as written, not normalised
        ("../web/shared", "systems/core/engine.md", None),
        ("missing", "Home.md", None),
    ],
)
def test_resolve_link_matching_rules(target: str, source: str, expected: str | None) -> None:
    resolved = resolve_link(target, make_page(source), PAGES)
    assert (resolved.relative_path if resolved else None) == expected


def test_resolve_link_rejects_a_path_listed_twice() -> None:
    pages = [make_page("systems/a.md"), make_page("systems/a.md")]
    assert resolve_link("systems/a", make_page("Home.md"), pages) is None


def test_link_targets_keeps_order_repeats_and_original_text() -> None:
    page = make_page(
        "Home.md",
        "[[engine|Engine]] [[ missing ]] [[systems/web/shared#Top]] [[engine]] [[shared]]",
    )
    targets, unresolved = link_targets(page, [page, *PAGES[1:]])
    assert [t.relative_path for t in targets] == [
        "systems/core/engine.md",
        "systems/web/shared.md",
        "systems/core/engine.md",
    ]
    assert unresolved == [" missing ", "shared"]
