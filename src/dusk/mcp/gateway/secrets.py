"""The values behind `${NAME}` in `_meta/mcp.yaml`.

They stay on this computer, in <DUSK_HOME>/mcp/<project>.env, which only the user can read. They
are not in Dusk's database, because each of its backups would hold another copy.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from dusk.common.errors import DuskError
from dusk.common.files import write_atomic
from dusk.constants import get_home

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def secrets_path(slug: str) -> Path:
    return get_home() / "mcp" / f"{slug}.env"


def read_secrets(slug: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for number, line in enumerate(_lines(slug), start=1):
        name, separator, value = line.partition("=")
        if separator and not line.lstrip().startswith("#"):
            try:
                values[name.strip()] = _unquote(value.strip())
            except ValueError:
                raise DuskError(f"{secrets_path(slug)}, line {number}: the quotes do not match") from None
    return values


def set_secret(slug: str, name: str, value: str) -> None:
    if not _NAME.fullmatch(name):
        raise DuskError(f"{name!r} is not a secret name; use letters, digits and _, such as API_TOKEN")
    if not value:
        raise DuskError("the value is empty, so nothing was saved")
    _write(slug, [*_without(slug, name), f"{name}={_quote(value)}"])


def remove_secret(slug: str, name: str) -> None:
    if name not in read_secrets(slug):
        raise DuskError(f"project {slug!r} has no secret named {name!r}")
    _write(slug, _without(slug, name))


def _lines(slug: str) -> list[str]:
    path = secrets_path(slug)
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def _without(slug: str, name: str) -> list[str]:
    return [line for line in _lines(slug) if line.partition("=")[0].strip() != name]


def _write(slug: str, lines: list[str]) -> None:
    path = secrets_path(slug)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # The file is replaced by one only its owner can read. resolve() keeps a link to it a link.
    write_atomic(path.resolve(), "".join(f"{line}\n" for line in lines))


def _quote(value: str) -> str:
    plain = value == value.strip() and value.isprintable() and value[0] not in "\"'"
    return value if plain else json.dumps(value)


def _unquote(text: str) -> str:
    if text[:1] == '"':
        return str(json.loads(text))
    if text[:1] == "'":
        if len(text) < 2 or text[-1] != "'":
            raise ValueError("unmatched quote")
        return text[1:-1]
    return text
