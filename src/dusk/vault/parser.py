"""Shared, dependency-free model of a vault: pages, frontmatter, wikilinks, config.

Used by the vault engine, drift auditor, MCP server, and web UI so every component
interprets pages, frontmatter, and wikilinks identically.
"""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path
from typing import Any


WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
FRONTMATTER_FIELD = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):(?:\s*(.*))?$")
CONFIG_PATH = Path("_meta") / "vault.json"
IGNORED_PARTS = {".git", ".obsidian"}


@dataclasses.dataclass
class Page:
    path: Path
    relative_path: str
    text: str
    frontmatter: dict[str, Any]
    assertions: list[dict[str, str]]


def parse_scalar(value: str) -> Any:
    value = value.strip()
    if not value:
        return ""
    if value.startswith("[") and value.endswith("]"):
        return [item.strip().strip("'\"") for item in value[1:-1].split(",") if item.strip()]
    if (value.startswith('"') and value.endswith('"')) or (
        value.startswith("'") and value.endswith("'")
    ):
        return value[1:-1]
    if value in {"true", "false"}:
        return value == "true"
    return value


def split_frontmatter(text: str) -> tuple[str, str, str] | None:
    if not text.startswith("---\n"):
        return None
    closing = re.search(r"^---\s*$", text[4:], re.MULTILINE)
    if not closing:
        return None
    end = 4 + closing.start()
    return text[4:end], text[4 + closing.end() :], text[: 4 + closing.end()]


def parse_frontmatter(raw: str) -> tuple[dict[str, Any], list[dict[str, str]]]:
    values: dict[str, Any] = {}
    lines = raw.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        match = FRONTMATTER_FIELD.match(line)
        if not match:
            index += 1
            continue
        key, value = match.groups()
        if key == "audit_assertions":
            index += 1
            continue
        if value:
            values[key] = parse_scalar(value)
            index += 1
            continue
        items: list[Any] = []
        index += 1
        while index < len(lines) and lines[index].startswith(("  ", "\t")):
            item = lines[index].strip()
            if item.startswith("- "):
                items.append(parse_scalar(item[2:]))
            index += 1
        values[key] = items if items else ""

    assertions: list[dict[str, str]] = []
    in_assertions = False
    current: dict[str, str] | None = None
    for line in lines:
        if FRONTMATTER_FIELD.match(line) and line.startswith("audit_assertions:"):
            in_assertions = True
            continue
        if in_assertions and line and not line.startswith((" ", "\t")):
            break
        if not in_assertions:
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        item = re.match(r"^\s+-\s+([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$", line)
        field = re.match(r"^\s+([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$", line)
        if item:
            if current:
                assertions.append(current)
            current = {item.group(1): str(parse_scalar(item.group(2)))}
        elif field and current is not None:
            current[field.group(1)] = str(parse_scalar(field.group(2)))
    if current:
        assertions.append(current)
    return values, assertions


def load_pages(docs_root: Path) -> list[Page]:
    pages: list[Page] = []
    for path in sorted(docs_root.rglob("*.md")):
        if IGNORED_PARTS.intersection(path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        split = split_frontmatter(text)
        if split is None:
            frontmatter, assertions = {}, []
        else:
            frontmatter, assertions = parse_frontmatter(split[0])
        pages.append(
            Page(path, path.relative_to(docs_root).as_posix(), text, frontmatter, assertions)
        )
    return pages


class LinkIndex:
    """Resolves wikilinks against one list of pages without scanning it for every link.

    Build one index and reuse it when resolving links for many pages. It reflects the pages it
    was built from, so build a new one after pages change.
    """

    def __init__(self, pages: list[Page]) -> None:
        self._by_path: dict[str, list[Page]] = {}
        self._by_stem: dict[str, list[Page]] = {}
        for page in pages:
            self._by_path.setdefault(page.relative_path.removesuffix(".md"), []).append(page)
            self._by_stem.setdefault(page.path.stem, []).append(page)

    def resolve(self, target: str, source: Page) -> Page | None:
        """Match by full path, then relative to the source page, then by unique file name."""
        target = target.strip().removesuffix(".md")
        relative = (Path(source.relative_path).parent / target).as_posix()
        for matches in (
            self._by_path.get(target),
            self._by_path.get(relative),
            self._by_stem.get(Path(target).name),
        ):
            if matches and len(matches) == 1:
                return matches[0]
        return None

    def targets(self, page: Page) -> tuple[list[Page], list[str]]:
        """Return the pages a page links to, and the link targets that resolve to nothing."""
        targets: list[Page] = []
        unresolved: list[str] = []
        for target in WIKILINK.findall(page.text):
            resolved = self.resolve(target, page)
            if resolved is None:
                unresolved.append(target)
            else:
                targets.append(resolved)
        return targets, unresolved


def resolve_link(target: str, source: Page, pages: list[Page]) -> Page | None:
    """Resolve one link. Use a LinkIndex directly to resolve links for many pages."""
    return LinkIndex(pages).resolve(target, source)


def link_targets(page: Page, pages: list[Page]) -> tuple[list[Page], list[str]]:
    """Resolve one page's links. Use a LinkIndex directly to resolve links for many pages."""
    return LinkIndex(pages).targets(page)


def load_config(docs_root: Path) -> dict[str, Any]:
    """Read _meta/vault.json. Raises FileNotFoundError or ValueError when unusable."""
    return json.loads((docs_root / CONFIG_PATH).read_text(encoding="utf-8"))


def root_strays(docs_root: Path, config: dict[str, Any]) -> list[str]:
    """Root entries the config does not allow. Unlisted hidden entries (.DS_Store) are ignored."""
    allowed = set(config["root"]["files"]) | set(config["root"]["dirs"]) | set(config["zones"])
    return sorted(
        entry.name
        for entry in docs_root.iterdir()
        if entry.name not in allowed and not entry.name.startswith(".")
    )
