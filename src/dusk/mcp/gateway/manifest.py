"""Reads, checks and edits a project's `_meta/mcp.yaml`, the list of its MCP servers."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
import stat
import textwrap
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from dusk.common.errors import DuskError
from dusk.common.files import write_atomic

MANIFEST_REL_PATH = "_meta/mcp.yaml"

# No double underscore: it separates the server from the tool in `<server>__<tool>`.
_SERVER_NAME = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*")
_SECRET = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


@dataclasses.dataclass(frozen=True)
class McpServerSpec:
    """One server: either a `url` to connect to or a `command` to run."""

    name: str
    url: str = ""
    headers: dict[str, str] = dataclasses.field(default_factory=dict)
    command: str = ""
    args: list[str] = dataclasses.field(default_factory=list)
    env: dict[str, str] = dataclasses.field(default_factory=dict)
    # Tools agents do not get
    hide: list[str] = dataclasses.field(default_factory=list)

    def settings(self) -> dict[str, Any]:
        """The settings this server uses, as they are written in the file."""
        return {name: value for name in SETTINGS if (value := getattr(self, name))}

    @property
    def fingerprint(self) -> str:
        """Changes when any setting does. An approval is for one fingerprint."""
        return hashlib.sha256(json.dumps(self.settings(), sort_keys=True).encode()).hexdigest()

    @property
    def secret_names(self) -> list[str]:
        texts = [self.url, *self.headers.values(), *self.args, *self.env.values()]
        return list(dict.fromkeys(name for text in texts for name in _SECRET.findall(text)))

    def with_secrets(self, secrets: Mapping[str, str]) -> McpServerSpec:
        """A copy with every `${NAME}` replaced. All of `secret_names` must be in `secrets`."""

        def fill(text: str) -> str:
            return _SECRET.sub(lambda match: secrets[match[1]], text)

        return dataclasses.replace(
            self,
            url=fill(self.url),
            headers={name: fill(value) for name, value in self.headers.items()},
            args=[fill(arg) for arg in self.args],
            env={name: fill(value) for name, value in self.env.items()},
        )


SETTINGS = tuple(field.name for field in dataclasses.fields(McpServerSpec) if field.name != "name")


@dataclasses.dataclass(frozen=True)
class McpManifest:
    servers: dict[str, McpServerSpec] = dataclasses.field(default_factory=dict)
    # What is wrong with the other entries, by server name. They do not stop the valid ones.
    errors: dict[str, str] = dataclasses.field(default_factory=dict)


def manifest_path(vault_path: Path) -> Path:
    return vault_path / MANIFEST_REL_PATH


def load_manifest(vault_path: Path) -> McpManifest:
    """The project's servers. A project without the file has none."""
    return parse_manifest(read_manifest_text(vault_path))


def read_manifest_text(vault_path: Path) -> str:
    """The file as it is, also when it has mistakes. Empty if the project has none."""
    path = manifest_path(vault_path)
    if not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise DuskError(f"cannot read {MANIFEST_REL_PATH}: {error}") from error


def write_manifest_text(vault_path: Path, text: str) -> None:
    """Replace the file, unless the new text has mistakes."""
    if errors := parse_manifest(text).errors:
        raise DuskError("\n".join(f"{name}: {problem}" for name, problem in errors.items()))
    _save(vault_path, text)


def _save(vault_path: Path, text: str) -> None:
    path = manifest_path(vault_path)
    mode = stat.S_IMODE(path.stat().st_mode) if path.is_file() else 0o644
    write_atomic(path.resolve(), text)
    path.chmod(mode)


def parse_manifest(text: str) -> McpManifest:
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        problem = getattr(error, "problem", None) or str(error)
        where = f"line {mark.line + 1}: " if mark else ""
        raise DuskError(f"{MANIFEST_REL_PATH} is not valid YAML: {where}{problem}") from error
    if raw is None:
        return McpManifest()
    if not isinstance(raw, dict):
        raise DuskError(f"{MANIFEST_REL_PATH} must be a mapping with `version` and `servers`")
    if raw.get("version", 1) != 1:
        raise DuskError(f"{MANIFEST_REL_PATH} has version {raw['version']!r}; this Dusk supports version 1")
    if unknown := [str(key) for key in raw if key not in ("version", "servers")]:
        raise DuskError(f"{MANIFEST_REL_PATH}: unknown setting {', '.join(unknown)}")
    entries = raw.get("servers") or {}
    if not isinstance(entries, dict):
        raise DuskError(f"{MANIFEST_REL_PATH}: `servers` must be a mapping of name to settings")

    manifest = McpManifest()
    for name, settings in entries.items():
        try:
            manifest.servers[str(name)] = parse_server(str(name), settings)
        except DuskError as error:
            manifest.errors[str(name)] = str(error)
    return manifest


def parse_server(name: str, settings: Any) -> McpServerSpec:
    """Check one entry. The error says what is wrong with it, without naming the server."""
    if not _SERVER_NAME.fullmatch(name):
        raise DuskError("the name must be lower-case letters and digits, with single - or _ between them")
    if not isinstance(settings, dict):
        raise DuskError("must be a mapping with `url` or `command`")
    if unknown := [str(key) for key in settings if key not in SETTINGS]:
        raise DuskError(f"unknown setting {', '.join(unknown)}; use {', '.join(SETTINGS)}")

    spec = McpServerSpec(
        name=name,
        url=_text(settings.get("url") or "", "url"),
        headers=_texts_by_name(settings, "headers"),
        command=_text(settings.get("command") or "", "command"),
        args=_texts(settings, "args"),
        env=_texts_by_name(settings, "env"),
        hide=_texts(settings, "hide"),
    )
    if bool(spec.url) == bool(spec.command):
        raise DuskError("needs either `url` or `command`, and not both")
    if spec.url and (spec.args or spec.env):
        raise DuskError("`args` and `env` only work with `command`")
    if spec.command and spec.headers:
        raise DuskError("`headers` only works with `url`")
    if spec.url and (urlsplit(spec.url).scheme not in ("http", "https") or not urlsplit(spec.url).netloc):
        raise DuskError("`url` must start with http:// or https://")
    for text in (spec.url, *spec.headers.values(), *spec.args, *spec.env.values()):
        if "${" in _SECRET.sub("", text):
            raise DuskError("a secret must be written ${NAME}, using letters, digits and _")
    return spec


def _text(value: Any, label: str) -> str:
    # bool is an int, and YAML reads yes, no, on and off as one: ask for quotes instead of guessing
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise DuskError(f"`{label}` must be text; put quotes around it")
    return str(value)


def _texts(settings: dict[str, Any], key: str) -> list[str]:
    value = settings.get(key) or []
    if not isinstance(value, list):
        raise DuskError(f"`{key}` must be a list")
    return [_text(item, key) for item in value]


def _texts_by_name(settings: dict[str, Any], key: str) -> dict[str, str]:
    value = settings.get(key) or {}
    if not isinstance(value, dict):
        raise DuskError(f"`{key}` must be a mapping")
    return {str(name): _text(item, f"{key}.{name}") for name, item in value.items()}


def add_server(vault_path: Path, spec: McpServerSpec) -> None:
    """Add an entry to the file, keeping its comments and layout."""

    def change(text: str, before: McpManifest) -> tuple[str, McpManifest]:
        if spec.name in before.servers or spec.name in before.errors:
            raise DuskError(f"{MANIFEST_REL_PATH} already has a server named {spec.name!r}")
        return _insert(text, spec), McpManifest({**before.servers, spec.name: spec}, before.errors)

    _edit(vault_path, change)


def remove_server(vault_path: Path, name: str) -> None:
    """Remove an entry from the file, keeping its comments and layout."""

    def change(text: str, before: McpManifest) -> tuple[str, McpManifest]:
        if name not in before.servers and name not in before.errors:
            raise DuskError(f"{MANIFEST_REL_PATH} has no server named {name!r}")
        return _cut(text, name), McpManifest(
            {key: value for key, value in before.servers.items() if key != name},
            {key: value for key, value in before.errors.items() if key != name},
        )

    _edit(vault_path, change)


def _edit(vault_path: Path, change: Callable[[str, McpManifest], tuple[str, McpManifest]]) -> None:
    before = read_manifest_text(vault_path)
    after, expected = change(before, parse_manifest(before))
    # The text is edited by line, so make sure that did what it should before saving it.
    try:
        correct = parse_manifest(after) == expected
    except DuskError:
        correct = False
    if not correct:
        raise DuskError(f"cannot edit {MANIFEST_REL_PATH} without changing its layout; edit it by hand")
    _save(vault_path, after)


def _find_servers(text: str) -> tuple[yaml.Node, yaml.Node] | None:
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    if isinstance(root, yaml.MappingNode):
        for key, value in root.value:
            if key.value == "servers":
                return key, value
    return None


def _insert(text: str, spec: McpServerSpec) -> str:
    entry = yaml.safe_dump(
        {spec.name: spec.settings()}, sort_keys=False, default_flow_style=None, allow_unicode=True, width=10_000
    )
    if text and not text.endswith("\n"):
        text += "\n"
    found = _find_servers(text)
    if found is None:
        return (text or "version: 1\n") + "servers:\n" + textwrap.indent(entry, "  ")

    lines = text.splitlines(keepends=True)
    key, servers = found
    if servers.value and isinstance(servers, yaml.MappingNode):
        at = _last_line(lines, servers)
        indent = " " * servers.value[0][0].start_mark.column
    else:
        at = key.start_mark.line + 1
        indent = "  "
        if servers.value or isinstance(servers, yaml.MappingNode):  # `servers: null` or `servers: {}`
            lines[at - 1] = "servers:\n"
    return "".join([*lines[:at], textwrap.indent(entry, indent), *lines[at:]])


def _cut(text: str, name: str) -> str:
    lines = text.splitlines(keepends=True)
    found = _find_servers(text)
    entries = found[1].value if found else []
    starts = [key.start_mark.line for key, _ in entries]
    index = next(i for i, (key, _) in enumerate(entries) if key.value == name)
    if index + 1 < len(starts):
        end = _skip_back(lines, starts[index + 1])
    else:
        end = _last_line(lines, found[1])
    return "".join([*lines[: starts[index]], *lines[end:]])


def _last_line(lines: list[str], node: yaml.Node) -> int:
    """The line after a block's last setting."""
    return _skip_back(lines, node.end_mark.line + (1 if node.end_mark.column else 0))


def _skip_back(lines: list[str], at: int) -> int:
    """Move up past blank lines and comments, which belong to what follows them."""
    while at > 0 and (not lines[at - 1].strip() or lines[at - 1].lstrip().startswith("#")):
        at -= 1
    return at
