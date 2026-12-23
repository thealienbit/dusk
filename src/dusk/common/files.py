"""File helpers."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path


def content_hash(text: str) -> str:
    """A short, stable hash of text, used to detect changes made in the meantime."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def write_atomic(path: Path, text: str) -> None:
    """Write text so readers see either the old file or the new one, never a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
