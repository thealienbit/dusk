"""Core Vault engine enforcing the _meta/vault.json contract on every read and write."""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from dusk.core.parser import (
    IGNORED_PARTS,
    WIKILINK,
    LinkIndex,
    Page,
    link_targets,
    load_config,
    load_pages,
    parse_frontmatter,
)


DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}[-_ ]*")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
FOLDER_NAME = re.compile(r"^_?[a-z0-9]+(-[a-z0-9]+)*$")
PLAIN_SCALAR = re.compile(r"^[A-Za-z0-9_./][A-Za-z0-9_./-]*$")
TOP_LEVEL_FIELD = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):(.*)$")
# Required fields whose empty value is meaningful: never validated, or no own paths.
EMPTY_ALLOWED = {"last_validated_commit", "source_paths"}


class VaultError(Exception):
    """A request the vault contract refuses. The message says what to do instead."""


@dataclasses.dataclass(frozen=True)
class SourceSpec:
    """A source repository checkout and the branch shared docs track against."""

    path: Path
    branch: str = "main"
    remote: str = "origin"


def resolve_tracked_ref(spec: SourceSpec) -> str | None:
    """Resolve `<remote>/<branch>` if present, falling back to local `<branch>`."""
    for ref in (
        f"refs/remotes/{spec.remote}/{spec.branch}",
        f"refs/heads/{spec.branch}",
        spec.branch,
    ):
        res = subprocess.run(
            ["git", "-C", str(spec.path), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            if ref.startswith("refs/remotes/"):
                return f"{spec.remote}/{spec.branch}"
            if ref.startswith("refs/heads/"):
                return spec.branch
            return ref
    return None


# --- text helpers -----------------------------------------------------------------


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    slug = DATE_PREFIX.sub("", slug)[:80].strip("-")
    if not slug:
        raise VaultError(f"cannot derive a file name from {title!r}; give a title with letters")
    return slug


def split_text(text: str) -> tuple[list[str] | None, str]:
    """Frontmatter lines (without the --- fences) and the body; None when there is none."""
    lines = text.split("\n")
    if lines and lines[0] == "---":
        for index in range(1, len(lines)):
            if lines[index].strip() == "---":
                return lines[1:index], "\n".join(lines[index + 1 :])
    return None, text


def join_text(frontmatter: list[str] | None, body: str) -> str:
    if frontmatter is None:
        return body
    return "---\n" + "\n".join(frontmatter) + "\n---\n" + body


def parse_text(text: str) -> tuple[dict[str, Any], list[dict[str, str]]]:
    frontmatter, _ = split_text(text)
    if frontmatter is None:
        return {}, []
    return parse_frontmatter("\n".join(frontmatter))


def render_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(str(item) for item in value) + "]"
    text = str(value)
    if text and (text[0] in "[{#&*!|>'\"%@`" or ": " in text or " #" in text):
        return '"' + text.replace('"', "'") + '"'
    return text


def render_record_value(value: Any) -> str:
    """One field of a record, in a form that both YAML and `parse_scalar` read back unchanged."""
    if isinstance(value, bool):
        return render_value(value)
    text = "" if value is None else str(value)
    if PLAIN_SCALAR.match(text) and text not in ("true", "false", "null", "yes", "no"):
        return text
    if "\n" not in text:
        if "'" not in text:
            return f"'{text}'"
        if '"' not in text and "\\" not in text:
            return f'"{text}"'
    raise VaultError(
        f"cannot write {text!r} in frontmatter: it mixes quotes or spans lines; "
        "in a pattern, write a single quote as \\x27"
    )


def render_field(field: str, value: Any) -> list[str]:
    """The frontmatter lines for a field; a list of records (audit_assertions) becomes a block."""
    if not (isinstance(value, (list, tuple)) and value and all(isinstance(item, dict) for item in value)):
        return [f"{field}: {render_value(value)}".rstrip()]
    lines = [f"{field}:"]
    for record in value:
        if not record:
            raise VaultError(f"{field} has an empty entry")
        for index, (key, item) in enumerate(record.items()):
            lines.append(f"{'    ' if index else '  - '}{key}: {render_record_value(item)}")
    return lines


def set_field(frontmatter: list[str], field: str, value: Any) -> list[str]:
    """Replace a top-level field and its indented continuation lines; None removes it."""
    result: list[str] = []
    replaced = False
    index = 0
    while index < len(frontmatter):
        line = frontmatter[index]
        if re.match(rf"^{re.escape(field)}:(\s|$)", line):
            index += 1
            while index < len(frontmatter) and frontmatter[index].startswith((" ", "\t")):
                index += 1
            if value is not None and not replaced:
                result.extend(render_field(field, value))
            replaced = True
            continue
        result.append(line)
        index += 1
    if not replaced and value is not None:
        result.extend(render_field(field, value))
    return result


def strip_template_comments(frontmatter: list[str]) -> list[str]:
    """Drop `# hint` comments from top-level template values so they never become values."""
    cleaned: list[str] = []
    for line in frontmatter:
        match = TOP_LEVEL_FIELD.match(line)
        if match:
            value = re.sub(r"(^|\s+)#.*$", "", match.group(2)).strip()
            line = f"{match.group(1)}: {value}".rstrip()
        cleaned.append(line)
    return cleaned


def heading_lines(lines: list[str]) -> dict[int, tuple[int, str]]:
    """Line index -> (level, text) for headings outside fenced code blocks."""
    headings: dict[int, tuple[int, str]] = {}
    fenced = False
    for index, line in enumerate(lines):
        if FENCE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue
        match = HEADING.match(line)
        if match:
            headings[index] = (len(match.group(1)), match.group(2).strip())
    return headings


def find_section(lines: list[str], heading_path: str) -> tuple[int, int]:
    """(heading line, end line) for `A::B`, matching heading text case-insensitively."""
    headings = heading_lines(lines)
    start, end, level, found = 0, len(lines), 0, -1
    for name in (part.strip().lower() for part in heading_path.split("::")):
        found = next(
            (
                index
                for index in range(start, end)
                if index in headings
                and headings[index][0] > level
                and headings[index][1].lower() == name
            ),
            -1,
        )
        if found < 0:
            raise VaultError(f"heading not found: {name!r} (in {heading_path!r})")
        level = headings[found][0]
        end = next(
            (index for index in range(found + 1, end) if index in headings and headings[index][0] <= level),
            end,
        )
        start = found + 1
    return found, end


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def replace_link_targets(text: str, replacement: Callable[[str], str | None]) -> tuple[str, int]:
    """Rewrite the target part of each wikilink, keeping any #heading and |alias."""
    count = 0

    def substitute(match: re.Match[str]) -> str:
        nonlocal count
        new_target = replacement(match.group(1))
        if new_target is None:
            return match.group(0)
        count += 1
        offset = match.start(1) - match.start(0)
        whole = match.group(0)
        return whole[:offset] + new_target + whole[offset + len(match.group(1)) :]

    return WIKILINK.sub(substitute, text), count


# --- the vault ----------------------------------------------------------------------


class Vault:
    def __init__(
        self,
        root: Path,
        sources: dict[str, Path | SourceSpec] | None = None,
    ) -> None:
        self.root = root.resolve()
        self.source_specs: dict[str, SourceSpec] = {}
        self.sources: dict[str, Path] = {}
        for name, val in (sources or {}).items():
            if isinstance(val, SourceSpec):
                spec = SourceSpec(path=val.path.resolve(), branch=val.branch, remote=val.remote)
                self.source_specs[name] = spec
                self.sources[name] = spec.path
            else:
                resolved = val.resolve()
                self.sources[name] = resolved
        self.today: Callable[[], dt.date] = dt.date.today

    # configuration and paths

    def config(self) -> dict[str, Any]:
        try:
            return load_config(self.root)
        except (OSError, ValueError) as error:
            raise VaultError(f"_meta/vault.json is unusable: {error}") from error

    def resolve(self, relative: str, must_exist: bool = True) -> tuple[Path, str]:
        relative = (relative or "").strip().replace("\\", "/")
        if relative.startswith("/") or re.match(r"^[A-Za-z]:", relative):
            raise VaultError("paths are vault-relative; drop the leading / or drive letter")
        pure = PurePosixPath(relative or ".")
        if ".." in pure.parts:
            raise VaultError("paths may not contain '..'")
        if IGNORED_PARTS.intersection(pure.parts):
            raise VaultError("the server does not touch .git/ or .obsidian/")
        path = self.root / pure
        if not path.resolve().is_relative_to(self.root):
            raise VaultError(f"{relative} resolves outside the vault")
        if must_exist and not path.exists():
            raise VaultError(f"{relative} does not exist")
        return path, pure.as_posix()

    def is_pushed(self, relative: str) -> bool:
        if relative == "Home.md":
            return True
        zone = self.config()["zones"].get(relative.split("/")[0], {})
        return bool(zone.get("pushed"))

    def check_name(self, relative: str, page_type: str | None) -> None:
        naming = self.config()["naming"]
        parts = PurePosixPath(relative).parts
        for folder in parts[1:-1]:
            if DATE_PREFIX.match(folder) or not FOLDER_NAME.match(folder):
                raise VaultError(f"folder name {folder!r} must be kebab-case with no date")
        name = parts[-1]
        pattern = naming["task_pattern"] if page_type == "task" else naming["pattern"]
        if re.match(naming["forbidden_prefix"], name) or not re.match(pattern, name):
            raise VaultError(
                f"file name {name!r} must be kebab-case with no date, "
                f"e.g. {slugify(Path(name).stem)}.md; put dates in created/updated"
            )

    def validate_destination(self, relative: str, page_type: str | None) -> None:
        """Rules 1, 2 and 10: a new or moved page must land where its type belongs."""
        config = self.config()
        parts = PurePosixPath(relative).parts
        if len(parts) < 2:
            raise VaultError(
                "nothing new goes in the vault root; use work/_inbox/ for a note you cannot place yet"
            )
        zone_name = parts[0]
        zone = config["zones"].get(zone_name)
        if zone is None:
            raise VaultError(f"{zone_name!r} is not a zone; zones are {', '.join(config['zones'])}")
        if zone.get("frozen"):
            raise VaultError("archive/ is frozen; only a finished epic folder moves there, with move")
        if not relative.endswith(".md"):
            raise VaultError("pages are Markdown files ending in .md")
        if page_type is None:
            if parts[:2] != ("work", "_inbox") or len(parts) != 3:
                raise VaultError(
                    "this page has no type; set its frontmatter with update first, "
                    "or move it to work/_inbox/"
                )
        else:
            types = zone.get("types", "*")
            if types != "*" and page_type not in types:
                raise VaultError(f"{zone_name}/ does not accept type {page_type!r}; it accepts {types}")
        if not zone.get("naming_exempt"):
            self.check_name(relative, page_type)
        if zone_name == "systems":
            areas = zone.get("areas", [])
            if len(parts) == 2 and page_type != "index":
                raise VaultError(f"system pages go in an area folder: {', '.join(areas)}")
            if len(parts) in (3, 4) and areas and parts[1] not in areas:
                raise VaultError(f"{parts[1]!r} is not a systems area; areas are {areas}")
            if len(parts) > 4:
                raise VaultError(
                    "systems pages are systems/<area>/<slug>.md or systems/<area>/<topic>/<slug>.md"
                )
        if zone_name == "work" and page_type is not None:
            self.check_work_location(parts, page_type)

    def check_work_location(self, parts: tuple[str, ...], page_type: str) -> None:
        work = self.config()["zones"]["work"]
        if parts[1] in work["special_dirs"]:
            accepted = work["special_dirs"][parts[1]]["types"]
            if len(parts) != 3 or (accepted != "*" and page_type not in accepted):
                raise VaultError(f"work/{parts[1]}/ holds {accepted} pages directly, no subfolders")
            return
        epic = parts[1]
        if len(parts) == 3:
            if parts[2] != f"{epic}.md" or page_type != "epic":
                raise VaultError(
                    f"the only page directly in work/{epic}/ is its manifest {epic}.md; "
                    "other pages go in design/, tasks/, notes/, or handover/"
                )
            return
        subdirs = work["epic"]["subdirs"]
        if len(parts) != 4 or parts[2] not in subdirs:
            raise VaultError(f"pages in an epic go in one of {', '.join(subdirs)}/, one level deep")
        if page_type not in subdirs[parts[2]]:
            raise VaultError(f"{parts[2]}/ holds {subdirs[parts[2]]} pages, not {page_type!r}")
        if not (self.root / "work" / epic / f"{epic}.md").exists():
            raise VaultError(f"epic {epic!r} has no manifest work/{epic}/{epic}.md; create the epic first")

    # validation

    def missing_required(
        self, frontmatter: dict[str, Any], assertions: list[dict[str, str]], page_type: str
    ) -> list[str]:
        missing: list[str] = []
        for field in self.config()["types"][page_type]["required"]:
            if field == "audit_assertions":
                if not assertions:
                    missing.append(field)
            elif field not in frontmatter:
                missing.append(field)
            elif field not in EMPTY_ALLOWED and frontmatter[field] in ("", [], None):
                missing.append(field)
        return missing

    def check_page(self, relative: str, new_text: str, old_text: str | None, warnings: list[str]) -> None:
        """Rules 4 and 9 for a page about to be written. old_text is None when creating."""
        creating = old_text is None
        config = self.config()
        if split_text(new_text)[0] is None:
            if creating:
                raise VaultError("a new page needs YAML frontmatter")
            warnings.append("page has no frontmatter")
        frontmatter, assertions = parse_text(new_text)
        old_frontmatter, old_assertions = parse_text(old_text) if old_text is not None else ({}, [])
        page_type = frontmatter.get("type")
        if not page_type:
            if creating:
                raise VaultError("a new page needs a type")
            warnings.append("page has no type")
        elif page_type not in config["types"]:
            raise VaultError(f"unknown type {page_type!r}; types are {', '.join(config['types'])}")
        else:
            missing = self.missing_required(frontmatter, assertions, page_type)
            already = (
                self.missing_required(old_frontmatter, old_assertions, page_type)
                if old_frontmatter.get("type") == page_type
                else []
            )
            introduced = [field for field in missing if field not in already]
            if introduced:
                raise VaultError(f"required for {page_type}: {', '.join(introduced)}")
            if missing:
                warnings.append(f"still missing (already missing before this edit): {', '.join(missing)}")
            for key in ("status", "kind"):
                allowed = config["types"][page_type].get(key)
                value = frontmatter.get(key)
                changed = creating or value != old_frontmatter.get(key)
                if allowed and value not in ("", None) and value not in allowed and changed:
                    raise VaultError(f"{key} {value!r} is not one of {allowed}")
            zone = config["zones"].get(relative.split("/")[0])
            changed_type = creating or page_type != old_frontmatter.get("type")
            accepted = zone.get("types", "*") if zone else "*"
            if accepted != "*" and page_type not in accepted and changed_type:
                raise VaultError(f"{relative.split('/')[0]}/ does not accept type {page_type!r}")
        self.check_push_links(relative, new_text, old_text)

    def check_push_links(self, relative: str, new_text: str, old_text: str | None) -> None:
        """Rule 9: a pushed page may not gain a link that resolves into work/."""
        if not self.is_pushed(relative):
            return
        pages = [page for page in load_pages(self.root) if page.relative_path != relative]

        def work_links(text: str) -> set[str]:
            frontmatter, assertions = parse_text(text)
            page = Page(self.root / relative, relative, text, frontmatter, assertions)
            targets, _ = link_targets(page, [*pages, page])
            return {target.relative_path for target in targets if target.relative_path.startswith("work/")}

        added = work_links(new_text) - (work_links(old_text) if old_text is not None else set())
        if added:
            raise VaultError(
                f"{relative} is pushed and may not link into work/ (not pushed): {', '.join(sorted(added))}"
            )

    def check_commit(self, frontmatter: dict[str, Any], value: str, warnings: list[str]) -> None:
        """Rule 7: last_validated_commit must name a real commit on the tracked branch."""
        if not value:
            return
        repository = str(frontmatter.get("source_repo", ""))
        if repository == "cross-cutting":
            pairs = re.findall(r"([A-Za-z0-9_-]+)@([0-9a-f]+)", value)
        else:
            pairs = [(repository, value)]
        for name, revision in pairs:
            spec = self.source_specs.get(name)
            root = spec.path if spec is not None else self.sources.get(name)
            if root is None:
                warnings.append(
                    f"could not verify {name}@{revision}; register source {name} for this project"
                )
                continue
            result = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}"],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                raise VaultError(f"{revision} is not a commit in {name} ({root})")
            if spec is not None:
                ref = resolve_tracked_ref(spec)
                if ref is not None:
                    anc = subprocess.run(
                        ["git", "-C", str(root), "merge-base", "--is-ancestor", revision, ref],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if anc.returncode != 0:
                        raise VaultError(
                            f"{revision} is not on tracked branch {ref!r} of {name}; "
                            "shared docs must validate against the tracked branch"
                        )

    # reading

    def read_page(self, relative: str) -> tuple[Path, str, str]:
        path, relative = self.resolve(relative)
        if not path.is_file():
            raise VaultError(f"{relative} is a folder; use list")
        return path, relative, path.read_text(encoding="utf-8")

    def list(
        self,
        path: str = "",
        recursive: bool = False,
        page_type: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        folder, relative = self.resolve(path)
        if not folder.is_dir():
            raise VaultError(f"{relative} is a file; use read")
        if recursive:
            items = sorted(p for p in folder.rglob("*.md") if not IGNORED_PARTS.intersection(p.parts))
        else:
            items = sorted(p for p in folder.iterdir() if not p.name.startswith("."))
        entries: list[dict[str, Any]] = []
        for item in items:
            item_path = item.relative_to(self.root).as_posix()
            if item.is_dir():
                entry: dict[str, Any] = {"path": item_path + "/", "kind": "folder"}
            elif item.suffix == ".md":
                frontmatter, _ = parse_text(item.read_text(encoding="utf-8"))
                entry = {
                    "path": item_path,
                    "kind": "page",
                    "type": frontmatter.get("type"),
                    "status": frontmatter.get("status"),
                    "updated": frontmatter.get("updated"),
                }
            else:
                entry = {"path": item_path, "kind": "file"}
            if page_type and entry.get("type") != page_type:
                continue
            entries.append(entry)
        offset = int(cursor or 0)
        page = entries[offset : offset + limit]
        more = offset + limit < len(entries)
        return {"entries": page, "next_cursor": str(offset + limit) if more else None}

    def read(self, path: str, section: str | None = None) -> dict[str, Any]:
        _, relative, text = self.read_page(path)
        frontmatter_lines, body = split_text(text)
        frontmatter, assertions = parse_text(text)
        content = body
        if section:
            lines = body.split("\n")
            start, end = find_section(lines, section)
            content = "\n".join(lines[start:end])
        pages = load_pages(self.root)
        page = next((p for p in pages if p.relative_path == relative), None)
        targets, unresolved = link_targets(page, pages) if page else ([], [])
        result: dict[str, Any] = {
            "path": relative,
            "hash": content_hash(text),
            "frontmatter": frontmatter,
            "content": content,
            "links": sorted({target.relative_path for target in targets}),
            "unresolved_links": unresolved,
        }
        if assertions:
            result["audit_assertions"] = assertions
        if frontmatter_lines is None:
            result["frontmatter"] = None
        return result

    def search(
        self,
        query: str,
        scope: str = "both",
        zone: str | None = None,
        path_prefix: str | None = None,
        tag: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        query = query.strip()
        if not query:
            raise VaultError("query is empty")
        if len(query) > 2 and query.startswith("/") and query.endswith("/"):
            try:
                pattern = re.compile(query[1:-1], re.IGNORECASE)
            except re.error as error:
                raise VaultError(f"invalid regex: {error}") from error
            line_matches: Callable[[str], bool] = lambda line: bool(pattern.search(line))
            whole_matches = line_matches
        else:
            if len(query) > 1 and query.startswith('"') and query.endswith('"'):
                words = [query[1:-1].lower()]
            else:
                words = query.lower().split()
            line_matches = lambda line: any(word in line.lower() for word in words)
            whole_matches = lambda text: all(word in text.lower() for word in words)
        hits: list[dict[str, Any]] = []
        for page in load_pages(self.root):
            relative = page.relative_path
            if zone and relative.split("/")[0] != zone:
                continue
            if path_prefix and not relative.startswith(path_prefix):
                continue
            if tag:
                tags = page.frontmatter.get("tags") or []
                if tag not in (tags if isinstance(tags, list) else [tags]):
                    continue
            name_hit = scope in ("filename", "both") and whole_matches(relative)
            line_hits: list[dict[str, Any]] = []
            if scope in ("content", "both") and whole_matches(page.text):
                for number, line in enumerate(page.text.split("\n"), start=1):
                    if line_matches(line):
                        line_hits.append({"line": number, "snippet": line.strip()[:200]})
            if name_hit or line_hits:
                hits.append(
                    {
                        "path": relative,
                        "type": page.frontmatter.get("type"),
                        "filename_match": name_hit,
                        "match_count": len(line_hits),
                        "lines": line_hits[:5],
                    }
                )
        hits.sort(key=lambda hit: (not hit["filename_match"], -hit["match_count"], hit["path"]))
        return {"hits": hits[:limit], "total": len(hits)}

    def query(
        self,
        where: list[dict[str, Any]] | None = None,
        zone: str | None = None,
        page_type: str | None = None,
        stale: bool = False,
        fields: list[str] | None = None,
        sort: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        today = self.today()
        fields = fields or ["type", "status", "updated"]

        def value_of(page: Page, field: str) -> Any:
            if field == "path":
                return page.relative_path
            if field == "zone":
                return page.relative_path.split("/")[0]
            return page.frontmatter.get(field)

        def holds(page: Page, condition: dict[str, Any]) -> bool:
            field = condition.get("field")
            operator = condition.get("op", "eq")
            expected = condition.get("value")
            if not field:
                raise VaultError("each where condition needs a field")
            actual = value_of(page, field)
            if operator == "exists":
                present = actual not in (None, "", [])
                return present == (True if expected is None else bool(expected))
            if actual in (None, ""):
                return operator == "ne"
            if operator == "eq":
                return str(actual) == str(expected)
            if operator == "ne":
                return str(actual) != str(expected)
            if operator == "in":
                return str(actual) in [str(item) for item in (expected or [])]
            if operator == "contains":
                return str(expected) in actual if isinstance(actual, list) else str(expected) in str(actual)
            if operator in ("lt", "gt"):
                try:
                    left, right = float(actual), float(expected)
                except (TypeError, ValueError):
                    left, right = str(actual), str(expected)
                return left < right if operator == "lt" else left > right
            raise VaultError(f"unknown op {operator!r}; ops are eq, ne, in, contains, exists, lt, gt")

        def is_stale(page: Page) -> bool:
            try:
                updated = dt.date.fromisoformat(str(page.frontmatter.get("updated", "")))
                ttl = int(str(page.frontmatter.get("ttl_days", "")))
            except ValueError:
                return False
            return (today - updated).days > ttl

        rows: list[dict[str, Any]] = []
        for page in load_pages(self.root):
            if zone and page.relative_path.split("/")[0] != zone:
                continue
            if page_type and page.frontmatter.get("type") != page_type:
                continue
            if stale and not is_stale(page):
                continue
            if not all(holds(page, condition) for condition in (where or [])):
                continue
            rows.append({"path": page.relative_path, **{field: value_of(page, field) for field in fields}})
        if sort:
            field, descending = sort.lstrip("-"), sort.startswith("-")
            present = [row for row in rows if row.get(field) not in (None, "")]
            absent = [row for row in rows if row.get(field) in (None, "")]
            present.sort(key=lambda row: str(row.get(field)), reverse=descending)
            rows = present + absent
        return {"rows": rows[:limit], "total": len(rows)}

    def links(
        self,
        path: str | None = None,
        direction: str = "both",
        depth: int = 1,
        unresolved: bool = False,
    ) -> dict[str, Any]:
        pages = load_pages(self.root)
        index = LinkIndex(pages)
        if unresolved:
            report = [
                {"page": page.relative_path, "target": target}
                for page in pages
                for target in index.targets(page)[1]
            ]
            return {"unresolved": report}
        if not path:
            raise VaultError("give a path, or unresolved: true for the vault-wide report")
        _, start = self.resolve(path)
        if direction not in ("out", "back", "both"):
            raise VaultError("direction is out, back, or both")
        outgoing = {page.relative_path: {t.relative_path for t in index.targets(page)[0]} for page in pages}
        incoming: dict[str, set[str]] = {}
        for source, targets in outgoing.items():
            for target in targets:
                incoming.setdefault(target, set()).add(source)
        types = {page.relative_path: page.frontmatter.get("type") for page in pages}
        nodes, edges, frontier = {start}, set(), {start}
        for _ in range(max(1, min(depth, 3))):
            reached: set[str] = set()
            for node in frontier:
                if direction in ("out", "both"):
                    for target in outgoing.get(node, ()):
                        edges.add((node, target))
                        reached.add(target)
                if direction in ("back", "both"):
                    for source in incoming.get(node, ()):
                        edges.add((source, node))
                        reached.add(source)
            frontier = reached - nodes
            nodes |= reached
        return {
            "nodes": [{"path": node, "type": types.get(node)} for node in sorted(nodes)],
            "edges": [{"from": source, "to": target} for source, target in sorted(edges)],
        }

    # writing

    def create(
        self,
        page_type: str,
        title: str,
        epic: str | None = None,
        area: str | None = None,
        task_id: str | None = None,
        frontmatter: dict[str, Any] | None = None,
        body: str | None = None,
        path: str | None = None,
    ) -> dict[str, Any]:
        config = self.config()
        type_config = config["types"].get(page_type)
        if type_config is None:
            raise VaultError(f"unknown type {page_type!r}; types are {', '.join(config['types'])}")
        epic_slug = slugify(epic) if epic else None
        if path is not None:
            _, relative = self.resolve(path, must_exist=False)
        else:
            relative = self.derive_path(page_type, title, epic_slug, area, task_id)
        self.validate_destination(relative, page_type)
        target = self.root / relative
        if target.exists():
            raise VaultError(f"{relative} already exists; read or update it, or choose another title")

        today = self.today().isoformat()
        template = type_config.get("template")
        template_path = self.root / "_meta" / "templates" / template if template else None
        if template_path and template_path.exists():
            template_frontmatter, template_body = split_text(template_path.read_text(encoding="utf-8"))
        else:
            template_frontmatter, template_body = [f"type: {page_type}"], "\n# <title>\n"
        lines = strip_template_comments(template_frontmatter or [f"type: {page_type}"])
        values: dict[str, Any] = {"type": page_type}
        for field in ("created", "updated"):
            if any(line.startswith(f"{field}:") for line in lines) or field in type_config["required"]:
                values[field] = today
        if epic_slug and page_type != "epic":
            values["epic"] = epic_slug
        values.update(frontmatter or {})
        for field, value in values.items():
            lines = set_field(lines, field, value)

        if body is not None:
            text_body = body.strip("\n")
            if not text_body.startswith("# "):
                text_body = f"# {title}\n\n{text_body}"
            new_body = f"\n{text_body}\n"
        else:
            body_lines = [line for line in template_body.split("\n") if not line.startswith("<!-- Save as ")]
            for index, line in enumerate(body_lines):
                if line.startswith("# "):
                    line = line.replace("<date>", today)
                    body_lines[index] = (
                        re.sub(r"<[^>]+>", lambda _: title, line, count=1) if "<" in line else f"# {title}"
                    )
                    break
            new_body = re.sub(r"^\n{3,}", "\n\n", "\n".join(body_lines))
        text = join_text(lines, new_body)

        warnings: list[str] = []
        self.check_page(relative, text, None, warnings)
        if "last_validated_commit" in (frontmatter or {}):
            self.check_commit(parse_text(text)[0], str(frontmatter["last_validated_commit"]), warnings)
        write_atomic(target, text)
        return {
            "path": relative,
            "hash": content_hash(text),
            "frontmatter": parse_text(text)[0],
            "warnings": warnings,
        }

    def derive_path(
        self,
        page_type: str,
        title: str,
        epic: str | None,
        area: str | None,
        task_id: str | None,
    ) -> str:
        slug = slugify(title)
        if page_type == "system":
            if not area:
                areas = self.config()["zones"]["systems"].get("areas", [])
                raise VaultError(f"system pages need an area: {', '.join(areas)}")
            return f"systems/{area}/{slug}.md"
        if page_type == "reference":
            return f"reference/{slug}.md"
        if page_type == "decision":
            return f"decisions/{slug}.md"
        if page_type == "epic":
            name = epic or slug
            return f"work/{name}/{name}.md"
        if page_type in ("spec", "plan"):
            if not epic:
                raise VaultError(f"a {page_type} belongs to an epic; pass epic")
            return f"work/{epic}/design/{slug}.md"
        if page_type == "task":
            if not epic:
                return f"work/_tasks/{slug}.md"
            identifier = slugify(task_id) if task_id else self.next_task_id(epic)
            return f"work/{epic}/tasks/{identifier}-{slug}.md"
        if page_type in ("note", "handover"):
            folder = "notes" if page_type == "note" else "handover"
            return f"work/{epic}/{folder}/{slug}.md" if epic else f"work/_inbox/{slug}.md"
        raise VaultError(f"pass an explicit path for a {page_type} page")

    def next_task_id(self, epic: str) -> str:
        folder = self.root / "work" / epic / "tasks"
        numbers = [
            int(match.group(1))
            for entry in (folder.iterdir() if folder.is_dir() else [])
            if (match := re.match(r"^(\d{2})-", entry.name))
        ]
        return f"{max(numbers, default=0) + 1:02d}"

    def update(
        self, path: str, ops: list[dict[str, Any]], expected_hash: str | None = None
    ) -> dict[str, Any]:
        file_path, relative, old = self.read_page(path)
        if relative.split("/")[0] == "archive":
            raise VaultError("archive/ is frozen")
        if expected_hash and expected_hash != content_hash(old):
            raise VaultError(
                f"{relative} changed since it was read (now {content_hash(old)}); read it again"
            )
        if not ops:
            raise VaultError("give at least one op")
        zone = self.config()["zones"].get(relative.split("/")[0], {})
        append_only = bool(zone.get("append_only"))
        warnings: list[str] = []
        new = old
        for op in ops:
            new = self.apply_op(new, op, append_only, warnings)
        if new == old:
            return {"path": relative, "hash": content_hash(old), "changed": False, "warnings": warnings}
        frontmatter_lines, body = split_text(new)
        if frontmatter_lines is not None and any(line.startswith("updated:") for line in frontmatter_lines):
            new = join_text(set_field(frontmatter_lines, "updated", self.today().isoformat()), body)
        self.check_page(relative, new, old, warnings)
        write_atomic(file_path, new)
        return {"path": relative, "hash": content_hash(new), "changed": True, "warnings": warnings}

    def apply_op(self, text: str, op: dict[str, Any], append_only: bool, warnings: list[str]) -> str:
        kind = op.get("op")
        if append_only and not (kind == "set_frontmatter" and op.get("field") == "superseded_by"):
            raise VaultError(
                "decisions are append-only: create a new decision with supersedes, "
                "then set superseded_by on this one"
            )
        frontmatter_lines, body = split_text(text)
        if kind == "set_frontmatter":
            field = op.get("field")
            if not field or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", field):
                raise VaultError("set_frontmatter needs a field name")
            if field == "audit_assertions":
                raise VaultError("edit audit_assertions with replace_text on the frontmatter block")
            value = op.get("value")
            lines = set_field(frontmatter_lines or [], field, value)
            if field == "last_validated_commit":
                self.check_commit(parse_frontmatter("\n".join(lines))[0], str(value or ""), warnings)
            if field == "superseded_by" and value:
                body = self.with_supersession_banner(body, str(value))
            return join_text(lines, body)
        if kind in ("replace_section", "append_section"):
            heading, content = op.get("heading"), op.get("content")
            if not heading or content is None:
                raise VaultError(f"{kind} needs heading and content")
            lines = body.split("\n")
            start, end = find_section(lines, heading)
            block = content.strip("\n").split("\n")
            if kind == "replace_section":
                lines[start + 1 : end] = ["", *block, ""]
            else:
                last = end
                while last > start + 1 and not lines[last - 1].strip():
                    last -= 1
                lines[last:end] = ["", *block, ""]
            return join_text(frontmatter_lines, "\n".join(lines))
        if kind == "replace_text":
            old, new = op.get("old"), op.get("new")
            if not old or new is None:
                raise VaultError("replace_text needs old and new")
            count = text.count(old)
            if count != 1:
                raise VaultError(f"replace_text: old text found {count} times; it must match exactly once")
            return text.replace(old, new)
        if kind == "append":
            content = op.get("content")
            if not content:
                raise VaultError("append needs content")
            return text.rstrip("\n") + "\n\n" + content.strip("\n") + "\n"
        raise VaultError(
            f"unknown op {kind!r}; ops are set_frontmatter, replace_section, append_section, "
            "replace_text, append"
        )

    @staticmethod
    def with_supersession_banner(body: str, successor: str) -> str:
        if "> Superseded by" in body:
            return body
        lines = body.split("\n")
        heading = next((index for index, line in enumerate(lines) if line.startswith("# ")), -1)
        banner = f"> Superseded by {successor}."
        if heading < 0:
            return f"{banner}\n\n{body}"
        lines[heading + 1 : heading + 1] = ["", banner]
        return "\n".join(lines)

    def move(
        self,
        path: str,
        to: str,
        expected_hash: str | None = None,
        rewrite_links: bool = True,
    ) -> dict[str, Any]:
        source, relative = self.resolve(path)
        if relative.split("/")[0] == "archive":
            raise VaultError("archive/ is frozen")
        if source.is_dir():
            return self.archive_epic(relative, to)
        if source.suffix != ".md":
            raise VaultError("only Markdown pages and finished epic folders move")
        text = source.read_text(encoding="utf-8")
        if expected_hash and expected_hash != content_hash(text):
            raise VaultError(f"{relative} changed since it was read (now {content_hash(text)}); read it again")
        to = to.strip()
        destination = to if to.endswith(".md") else f"{to.strip('/')}/{slugify(source.stem)}.md"
        target, destination = self.resolve(destination, must_exist=False)
        if target.exists():
            raise VaultError(f"{destination} already exists")
        if destination.split("/")[0] == "archive":
            raise VaultError("only a whole finished epic moves to archive/: move work/<epic> to archive")
        page_type = parse_text(text)[0].get("type") or None
        self.validate_destination(destination, page_type)

        old_pages = load_pages(self.root)
        old_index = LinkIndex(old_pages)
        moved = next(page for page in old_pages if page.relative_path == relative)
        referrers = [
            page
            for page in old_pages
            if page is not moved
            and any(old_index.resolve(t, page) is moved for t in WIKILINK.findall(page.text))
        ]
        if destination.startswith("work/"):
            pushed = [page.relative_path for page in referrers if self.is_pushed(page.relative_path)]
            if pushed:
                raise VaultError(
                    f"pushed pages link to {relative} and would then link into work/: {', '.join(pushed)}"
                )
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, target)

        rewritten: list[str] = []
        skipped: list[str] = []
        if rewrite_links:
            new_pages = load_pages(self.root)
            new_stem = Path(destination).stem
            stem_unique = sum(1 for page in new_pages if page.path.stem == new_stem) == 1

            def replacement_for(page: Page) -> Callable[[str], str | None]:
                def replace(link: str) -> str | None:
                    if old_index.resolve(link, page) is not moved:
                        return None
                    if "/" in link.strip():
                        return destination.removesuffix(".md")
                    if new_stem == moved.path.stem:
                        return None
                    return new_stem if stem_unique else destination.removesuffix(".md")

                return replace

            for page in referrers:
                if page.relative_path.split("/")[0] == "archive":
                    skipped.append(page.relative_path)
                    continue
                new_text, count = replace_link_targets(page.text, replacement_for(page))
                if count:
                    write_atomic(page.path, new_text)
                    rewritten.append(page.relative_path)
        warnings = [f"archive page still links to the old path (frozen): {path}" for path in skipped]
        moved_now = next((p for p in load_pages(self.root) if p.relative_path == destination), None)
        if moved_now:
            _, unresolved = link_targets(moved_now, load_pages(self.root))
            warnings += [f"link from the moved page no longer resolves: [[{t}]]" for t in unresolved]
        return {"path": destination, "rewritten": rewritten, "warnings": warnings}

    def archive_epic(self, relative: str, to: str) -> dict[str, Any]:
        """Rule 10: a finished epic folder moves whole from work/<epic> to archive/<epic>."""
        parts = PurePosixPath(relative).parts
        if len(parts) != 2 or parts[0] != "work" or parts[1].startswith("_"):
            raise VaultError("only an epic folder (work/<epic>) moves as a folder, and only into archive/")
        epic = parts[1]
        if to.strip().strip("/") not in ("archive", f"archive/{epic}"):
            raise VaultError(f"an epic folder moves only to archive/{epic}")
        manifest = self.root / "work" / epic / f"{epic}.md"
        if not manifest.exists():
            raise VaultError(f"work/{epic} has no manifest {epic}.md")
        status = parse_text(manifest.read_text(encoding="utf-8"))[0].get("status")
        if status != "done":
            raise VaultError(
                f"epic status is {status!r}; finish the epic first: fold outcomes into systems/, "
                "extract decisions, set status: done"
            )
        destination = self.root / "archive" / epic
        if destination.exists():
            raise VaultError(f"archive/{epic} already exists")
        prefix = f"work/{epic}/"
        pages = load_pages(self.root)
        index = LinkIndex(pages)
        outward = sorted(
            f"{page.relative_path} -> {target.relative_path}"
            for page in pages
            if page.relative_path.startswith(prefix)
            for target in index.targets(page)[0]
            if target.relative_path.startswith("work/") and not target.relative_path.startswith(prefix)
        )
        if outward:
            raise VaultError(
                "archive/ is pushed and may not link into work/; resolve these links first: "
                + "; ".join(outward)
            )
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.replace(self.root / "work" / epic, destination)

        def replace(link: str) -> str | None:
            stripped = link.strip()
            if stripped.startswith(prefix):
                return f"archive/{epic}/" + stripped[len(prefix) :]
            return None

        rewritten: list[str] = []
        skipped: list[str] = []
        for page in load_pages(self.root):
            in_epic = page.relative_path.startswith(f"archive/{epic}/")
            if page.relative_path.startswith("archive/") and not in_epic:
                if any(t.strip().startswith(prefix) for t in WIKILINK.findall(page.text)):
                    skipped.append(page.relative_path)
                continue
            new_text, count = replace_link_targets(page.text, replace)
            if count:
                write_atomic(page.path, new_text)
                rewritten.append(page.relative_path)
        warnings = [f"archive page still links to the old path (frozen): {path}" for path in skipped]
        return {"path": f"archive/{epic}", "rewritten": rewritten, "warnings": warnings}
