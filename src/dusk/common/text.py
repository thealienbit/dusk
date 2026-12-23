"""Text helpers."""

from __future__ import annotations

import re

from dusk.common.errors import DuskError

DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}[-_ ]*")


def slugify(title: str) -> str:
    """A kebab-case name for a title, without a leading date, at most 80 characters."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    slug = DATE_PREFIX.sub("", slug)[:80].strip("-")
    if not slug:
        raise DuskError(f"cannot derive a file name from {title!r}; give a title with letters")
    return slug
