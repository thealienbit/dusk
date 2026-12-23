"""Deterministic source-backed documentation auditor and agent refresh queue.

When a source is configured with a `SourceSpec` (tracked branch), all git diffs,
tracked file listings, and `audit_assertions` inspect that git ref directly
(`origin/<branch>` falling back to `<branch>`) without ever switching or disturbing
the developer's local checkout or working tree.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import re
import subprocess
from pathlib import Path, PurePosixPath
from typing import Any

from dusk.common.git import SourceSpec, resolve_tracked_ref
from dusk.vault.parser import CONFIG_PATH, LinkIndex, Page, load_config, load_pages, root_strays


AUTO_MARKER_START = "<!-- docs-audit:stale:start -->"
AUTO_MARKER_END = "<!-- docs-audit:stale:end -->"


@dataclasses.dataclass
class Finding:
    level: str
    page: str
    message: str
    details: dict[str, Any] = dataclasses.field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class _ResolvedSource:
    root: Path
    ref: str | None  # None => legacy working-tree/HEAD mode; str => git ref mode
    requested_branch: str | None = None
    error: str | None = None


def run_git(root: Path, *arguments: str) -> tuple[int, str]:
    result = subprocess.run(
        ["git", "-C", str(root), *arguments],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode, result.stdout.strip()


def fetch_source(spec: SourceSpec) -> tuple[bool, str]:
    """Best-effort fetch `<remote> <branch>` when the remote exists."""
    code, remotes = run_git(spec.path, "remote")
    if code != 0 or spec.remote not in remotes.splitlines():
        return True, ""
    fcode, out = run_git(spec.path, "fetch", "--quiet", spec.remote, spec.branch)
    return fcode == 0, out


def _resolve_sources(
    roots: dict[str, Path | SourceSpec] | None,
    fetch: bool = False,
) -> dict[str, _ResolvedSource]:
    resolved: dict[str, _ResolvedSource] = {}
    for name, val in (roots or {}).items():
        if isinstance(val, SourceSpec):
            if fetch:
                fetch_source(val)
            ref = resolve_tracked_ref(val)
            if ref is None:
                resolved[name] = _ResolvedSource(
                    root=val.path,
                    ref=None,
                    requested_branch=f"{val.remote}/{val.branch}",
                    error=(
                        f"tracked branch '{val.remote}/{val.branch}' (or '{val.branch}') "
                        f"does not exist in {name}"
                    ),
                )
            else:
                resolved[name] = _ResolvedSource(
                    root=val.path,
                    ref=ref,
                    requested_branch=ref,
                )
        else:
            resolved[name] = _ResolvedSource(root=val, ref=None)
    return resolved


def current_commit(source: _ResolvedSource) -> str | None:
    target = source.ref or "HEAD"
    code, output = run_git(source.root, "rev-parse", target)
    return output if code == 0 else None


def commit_exists(source: _ResolvedSource, revision: str) -> bool:
    code, _ = run_git(source.root, "rev-parse", "--verify", f"{revision}^{{commit}}")
    if code != 0:
        return False
    if source.ref is not None:
        anc, _ = run_git(source.root, "merge-base", "--is-ancestor", revision, source.ref)
        return anc == 0
    return True


def changed_paths(source: _ResolvedSource, previous: str, paths: list[str]) -> list[str]:
    if not paths:
        return []
    target = source.ref or "HEAD"
    _, committed = run_git(source.root, "diff", "--name-only", f"{previous}..{target}", "--", *paths)
    changes = [line for line in committed.splitlines() if line]
    if source.ref is None:
        _, working_tree = run_git(
            source.root, "status", "--porcelain", "--untracked-files=all", "--", *paths
        )
        changes.extend(line for line in working_tree.splitlines() if line)
    return changes


def tracked_paths(source: _ResolvedSource, paths: list[str]) -> list[str]:
    if not paths:
        return []
    if source.ref is not None:
        _, output = run_git(source.root, "ls-tree", "-r", "--name-only", source.ref, "--", *paths)
        return [line for line in output.splitlines() if line]
    _, output = run_git(source.root, "ls-files", "--", *paths)
    return [line for line in output.splitlines() if line]


def _path_exists_in_source(source: _ResolvedSource, rel_path: str) -> bool:
    clean = rel_path.strip().rstrip("/")
    if source.ref is None:
        return (source.root / clean).exists()
    if not clean or clean == ".":
        return True
    code, _ = run_git(source.root, "cat-file", "-e", f"{source.ref}:{clean}")
    return code == 0


def _glob_matches_in_source(source: _ResolvedSource, pattern: str) -> bool:
    if source.ref is None:
        return bool(list(source.root.glob(pattern)))
    code, output = run_git(source.root, "ls-tree", "-r", "--name-only", source.ref)
    if code != 0:
        return False
    for rel in output.splitlines():
        if PurePosixPath(rel).match(pattern):
            return True
    return False


def _read_file_in_source(source: _ResolvedSource, rel_path: str) -> tuple[str | None, str | None]:
    """Return (content, error_message)."""
    clean = rel_path.strip().lstrip("/")
    if source.ref is None:
        candidate = source.root / clean
        if not candidate.is_file():
            return None, "missing"
        if candidate.stat().st_size > 5_000_000:
            return None, "too_large"
        return candidate.read_text(encoding="utf-8"), None

    tcode, obj_type = run_git(source.root, "cat-file", "-t", f"{source.ref}:{clean}")
    if tcode != 0 or obj_type != "blob":
        return None, "missing"
    scode, size_str = run_git(source.root, "cat-file", "-s", f"{source.ref}:{clean}")
    if scode == 0 and int(size_str or "0") > 5_000_000:
        return None, "too_large"
    res = subprocess.run(
        ["git", "-C", str(source.root), "show", f"{source.ref}:{clean}"],
        check=False,
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        return None, "missing"
    return res.stdout, None


def page_repositories(page: Page) -> list[str]:
    source_repo = page.frontmatter.get("source_repo", "")
    if source_repo == "cross-cutting":
        return sorted(
            {
                assertion.get("source_repo", "")
                for assertion in page.assertions
                if assertion.get("source_repo")
            }
        )
    return [str(source_repo)] if source_repo else []


def assertion_failure(
    assertion: dict[str, str],
    sources: dict[str, _ResolvedSource],
    default_repo: str,
) -> str | None:
    kind = assertion.get("kind")
    path = assertion.get("path", "")
    repository = assertion.get("source_repo", default_repo)
    source = sources.get(repository)
    if source is None:
        return f"assertion requires source '{repository}', but no root was provided"
    if source.error:
        return source.error
    label = f"{repository}@{source.ref}/{path}" if source.ref else f"{repository}/{path}"
    if kind == "path_exists":
        return None if _path_exists_in_source(source, path) else f"expected path does not exist: {label}"
    if kind == "glob_matches":
        return None if _glob_matches_in_source(source, path) else f"glob has no matches: {label}"
    if kind == "file_contains":
        content, err = _read_file_in_source(source, path)
        if err == "missing":
            return f"expected file does not exist: {label}"
        if err == "too_large":
            return f"refusing to scan file larger than 5 MB: {label}"
        try:
            pattern = assertion["pattern"]
            matches = re.search(pattern, content or "", re.MULTILINE)
        except KeyError:
            return f"file_contains assertion is missing a pattern: {label}"
        except re.error as error:
            return f"invalid assertion pattern for {label}: {error}"
        return None if matches else f"pattern did not match: {label}"
    return f"unsupported assertion kind: {kind!r}"


def parse_cross_cutting_revision(value: str) -> dict[str, str]:
    return dict(re.findall(r"([A-Za-z0-9_-]+)@([0-9a-f]+)", value))


def is_source_page(page: Page) -> bool:
    return page.frontmatter.get("type") in {"system", "reference"} and (
        page.relative_path.startswith("systems/") or page.relative_path.startswith("reference/")
    )


def update_field(text: str, field: str, value: str) -> str:
    return re.sub(rf"(?m)^{re.escape(field)}:.*$", f"{field}: {value}", text, count=1)


def with_staleness_marker(text: str, reasons: list[str]) -> str:
    marker = "\n".join(
        [
            AUTO_MARKER_START,
            "> [!warning] Documentation audit requires review",
            "> " + " ".join(reasons),
            AUTO_MARKER_END,
        ]
    )
    pattern = re.compile(
        rf"\n?{re.escape(AUTO_MARKER_START)}.*?{re.escape(AUTO_MARKER_END)}\n?", re.DOTALL
    )
    without_marker = pattern.sub("\n", text).rstrip() + "\n"
    return without_marker + "\n" + marker + "\n"


def without_staleness_marker(text: str) -> str:
    return re.sub(
        rf"\n?{re.escape(AUTO_MARKER_START)}.*?{re.escape(AUTO_MARKER_END)}\n?",
        "\n",
        text,
        flags=re.DOTALL,
    )


def audit(
    docs_root: Path,
    roots: dict[str, Path | SourceSpec] | None = None,
    only_sources: set[str] | None = None,
    graph_only: bool = False,
    write: bool = False,
    full: bool = False,
    today: dt.date | None = None,
    fetch: bool = False,
) -> list[Finding]:
    only_sources = only_sources or set()
    pages = load_pages(docs_root)
    index = LinkIndex(pages)
    findings: list[Finding] = []
    try:
        config = load_config(docs_root)
    except (OSError, ValueError) as error:
        findings.append(Finding("error", CONFIG_PATH.as_posix(), f"vault config is unusable: {error}"))
    else:
        for name in root_strays(docs_root, config):
            findings.append(
                Finding("error", name, f"not allowed in the vault root; see {CONFIG_PATH.as_posix()}")
            )
    home = next((page for page in pages if page.relative_path == "Home.md"), None)
    if home is None:
        findings.append(Finding("error", "Home.md", "navigation root is missing"))
    else:
        reachable: set[str] = set()
        queue = [home]
        while queue:
            page = queue.pop()
            if page.relative_path in reachable:
                continue
            reachable.add(page.relative_path)
            targets, _ = index.targets(page)
            queue.extend(targets)
        for page in pages:
            if is_source_page(page) and page.relative_path not in reachable:
                findings.append(Finding("error", page.relative_path, "page is unreachable from Home.md"))

    for page in pages:
        if not (page.relative_path == "Home.md" or is_source_page(page)):
            continue
        _, unresolved = index.targets(page)
        for target in unresolved:
            findings.append(Finding("error", page.relative_path, f"unresolved wikilink: [[{target}]]"))

    if graph_only:
        return findings

    sources = _resolve_sources(roots, fetch=fetch)
    today_date = today or dt.date.today()

    for page in pages:
        if not is_source_page(page):
            continue
        source_repo = str(page.frontmatter.get("source_repo", ""))
        if only_sources and source_repo not in only_sources:
            continue
        page_findings: list[str] = []
        page_details: dict[str, Any] = {
            "source_repo": source_repo,
            "last_validated_commit": page.frontmatter.get("last_validated_commit", ""),
        }
        for field in ("source_repo", "source_paths", "last_validated_commit", "ttl_days"):
            if field not in page.frontmatter:
                findings.append(Finding("error", page.relative_path, f"missing required frontmatter: {field}"))
        if not page.assertions:
            findings.append(Finding("error", page.relative_path, "missing audit_assertions"))
            continue
        if source_repo != "cross-cutting" and source_repo not in sources:
            findings.append(Finding("error", page.relative_path, f"missing source root: {source_repo}"))
            continue
        if source_repo != "cross-cutting" and sources[source_repo].error:
            findings.append(Finding("error", page.relative_path, sources[source_repo].error or "branch missing"))
            continue

        updated = str(page.frontmatter.get("updated", ""))
        try:
            age = (today_date - dt.date.fromisoformat(updated)).days
            ttl = int(str(page.frontmatter.get("ttl_days", "")))
            if age > ttl:
                page_findings.append(f"validation is {age - ttl} day(s) past its TTL")
        except ValueError:
            findings.append(Finding("error", page.relative_path, "updated and ttl_days must be ISO date/integer"))

        paths = page.frontmatter.get("source_paths", [])
        if not isinstance(paths, list):
            findings.append(Finding("error", page.relative_path, "source_paths must be a YAML list"))
            paths = []
        page_details["source_paths"] = paths
        if source_repo != "cross-cutting":
            src = sources[source_repo]
            if src.ref:
                page_details["tracked_ref"] = src.ref
            target = current_commit(src)
            page_details["target_commit"] = target[:8] if target else None
            for source_path in paths:
                if not _path_exists_in_source(src, str(source_path)):
                    ref_label = f"{source_repo}@{src.ref}" if src.ref else source_repo
                    page_findings.append(f"declared source path is missing: {ref_label}/{source_path}")
            revision = str(page.frontmatter.get("last_validated_commit", ""))
            if not revision:
                page_findings.append("page has never been validated")
            elif not commit_exists(src, revision):
                suffix = f" on {src.ref}" if src.ref else ""
                page_findings.append(f"last_validated_commit is unavailable{suffix}: {revision}")
            else:
                changes = changed_paths(src, revision, [str(path) for path in paths])
                if changes:
                    page_details["changed_files"] = changes
                    page_findings.append(
                        "declared source paths changed: " + ", ".join(changes[:5])
                    )
            if full:
                page_details["scoped_files"] = tracked_paths(src, [str(path) for path in paths])

        for assertion in page.assertions:
            failure = assertion_failure(assertion, sources, source_repo)
            if failure:
                page_findings.append(failure)

        if source_repo == "cross-cutting":
            required = page_repositories(page)
            missing = [repository for repository in required if repository not in sources]
            if missing:
                findings.append(
                    Finding("error", page.relative_path, "missing source root(s): " + ", ".join(missing))
                )
            revisions = parse_cross_cutting_revision(
                str(page.frontmatter.get("last_validated_commit", ""))
            )
            for repository in required:
                revision = revisions.get(repository)
                if not revision:
                    page_findings.append(f"missing validated commit for {repository}")
                    continue
                src = sources.get(repository)
                if src is None or src.error or not commit_exists(src, revision):
                    page_findings.append(
                        f"last_validated_commit is unavailable for {repository}: {revision}"
                    )
                    continue
                assertion_paths = [
                    assertion["path"]
                    for assertion in page.assertions
                    if assertion.get("source_repo") == repository and assertion.get("path")
                ]
                changes = changed_paths(src, revision, assertion_paths)
                if changes:
                    page_details.setdefault("changed_files", {})[repository] = changes
                    page_findings.append(
                        f"asserted cross-cutting evidence changed in {repository}: "
                        + ", ".join(changes[:5])
                    )
            page_details["target_commits"] = {
                name: commit[:8] if (not src.error and (commit := current_commit(src))) else None
                for name, src in sorted(sources.items())
            }

        if full:
            page_findings.append("full audit requested")

        if page_findings:
            findings.extend(
                Finding("drift", page.relative_path, reason, page_details) for reason in page_findings
            )
            if write:
                page.path.write_text(with_staleness_marker(page.text, page_findings), encoding="utf-8")
            continue

        if not write:
            continue
        revised = without_staleness_marker(page.text)
        if source_repo == "cross-cutting":
            revision = " · ".join(
                f"{name}@{commit[:8]}"
                for name, src in sorted(sources.items())
                if not src.error and (commit := current_commit(src))
            )
        else:
            revision = current_commit(sources[source_repo])
            assert revision is not None
            revision = revision[:8]
        if str(page.frontmatter.get("last_validated_commit", "")) != revision:
            revised = update_field(revised, "last_validated_commit", revision)
            revised = update_field(revised, "updated", today_date.isoformat())
        if revised != page.text:
            page.path.write_text(revised, encoding="utf-8")
    return findings


def build_refresh_queue(
    docs_root: Path,
    roots: dict[str, Path | SourceSpec] | None = None,
    only_sources: set[str] | None = None,
    full: bool = False,
    fetch: bool = False,
) -> dict[str, Any]:
    """Group audit findings into a structured per-page refresh queue for agents."""
    findings = audit(
        docs_root,
        roots=roots,
        only_sources=only_sources,
        graph_only=False,
        write=False,
        full=full,
        fetch=fetch,
    )
    errors: list[dict[str, Any]] = []
    by_page: dict[str, dict[str, Any]] = {}

    for finding in findings:
        if finding.level == "error":
            errors.append(finding.to_dict())
            continue
        entry = by_page.setdefault(
            finding.page,
            {
                "page": finding.page,
                "reasons": [],
                **finding.details,
            },
        )
        if finding.message not in entry["reasons"]:
            entry["reasons"].append(finding.message)

    queue = [by_page[key] for key in sorted(by_page)]
    return {
        "clean": not errors and not queue,
        "error_count": len(errors),
        "queued_count": len(queue),
        "errors": errors,
        "queue": queue,
        "instructions": (
            "For each queued page: inspect the actual source code on the tracked branch "
            "(tracked_ref) in source_paths from last_validated_commit to target_commit, "
            "update the page with `update`, and set last_validated_commit only after "
            "verifying the code. Re-run refresh_queue (max 5 passes) until clean."
        ),
    }
