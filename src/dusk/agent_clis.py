"""The agent CLIs Dusk can start, and the plain shell."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TerminalPreset:
    id: str
    label: str
    description: str
    binaries: tuple[str, ...]
    args: tuple[str, ...] = ()
    is_shell: bool = False


PRESETS: tuple[TerminalPreset, ...] = (
    TerminalPreset(
        id="agy",
        label="Antigravity (agy)",
        description="Interactive Antigravity CLI",
        binaries=("agy",),
    ),
    TerminalPreset(
        id="claude",
        label="Claude Code",
        description="Interactive Claude Code CLI",
        binaries=("claude",),
    ),
    TerminalPreset(
        id="codex",
        label="Codex",
        description="Interactive OpenAI Codex CLI",
        binaries=("codex",),
    ),
    TerminalPreset(
        id="opencode",
        label="OpenCode",
        description="Interactive OpenCode CLI",
        binaries=("opencode",),
    ),
    TerminalPreset(
        id="cursor",
        label="Cursor Agent",
        description="Interactive Cursor Agent CLI",
        binaries=("cursor-agent", "agent"),
    ),
    TerminalPreset(
        id="shell",
        label="Shell",
        description="Interactive login shell",
        binaries=(),
        is_shell=True,
    ),
)

PRESETS_BY_ID: dict[str, TerminalPreset] = {p.id: p for p in PRESETS}
