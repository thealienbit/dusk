"""The vault: Markdown pages and their contract, the drift auditor, and vault git sync."""

from dusk.common.files import content_hash
from dusk.common.git import SourceSpec
from dusk.common.text import slugify
from dusk.vault.parser import (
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
from dusk.vault.vault import Vault, VaultError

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
