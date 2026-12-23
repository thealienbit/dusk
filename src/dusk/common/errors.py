"""Dusk's base error."""

from __future__ import annotations


class DuskError(Exception):
    """A request Dusk refuses. The message says what to do instead."""
