"""Core stdlib-only vault engine: parser, vault operations, and drift auditor."""

from dusk.core.parser import (
    CONFIG_PATH,
    WIKILINK,
    LinkIndex,
    Page,
    link_targets,
    load_config,
    load_pages,
    parse_frontmatter,
    parse_scalar,
    resolve_link,
    root_strays,
    split_frontmatter,
)
from dusk.core.vault import SourceSpec, Vault, VaultError, content_hash, slugify

__all__ = [
    "CONFIG_PATH",
    "WIKILINK",
    "LinkIndex",
    "Page",
    "SourceSpec",
    "Vault",
    "VaultError",
    "content_hash",
    "link_targets",
    "load_config",
    "load_pages",
    "parse_frontmatter",
    "parse_scalar",
    "resolve_link",
    "root_strays",
    "slugify",
    "split_frontmatter",
]
