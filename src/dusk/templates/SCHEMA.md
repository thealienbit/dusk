---
type: meta
created: {{TODAY}}
updated: {{TODAY}}
---

# Vault Schema — the contract for this vault

Every page in this vault follows this schema. Agents and automated audits read this file
before creating or editing anything here. The machine-readable form of the same rules is
[`vault.json`](vault.json); when the two disagree, fix whichever is wrong in the same change.
Changes to this file are decisions — record them in `decisions/`.

This file covers structure. [`WRITING.md`](WRITING.md) covers how the text of a page
should read. Read both.

## Principles

1. **Three zones, structurally separate.** *How things are today* (`systems/`, `reference/`)
   never shares a document with *what we're doing about it* (`work/`) or *how we got here*
   (`decisions/`, `archive/`).
2. **One canonical home per item — no mirrors.** A spec, task, or note lives in exactly one
   place. In-progress work lives in `work/` and nowhere else — never the vault root.
3. **Shared documentation is pushed; in-progress work is not.** `systems/`, `reference/`,
   `decisions/`, and `archive/` are committed and pushed. `work/` stays local. The
   `.gitignore` allowlist enforces this.
4. **Provenance over confidence.** Current-state claims carry `source_repo`, `source_paths`,
   and `last_validated_commit`.
5. **History is append-only.** Accepted decisions and frozen specs are never edited — write
   a new one and link it with `supersedes` / `superseded_by`.
6. **Agents rewrite the mechanical, flag the human.** Reference and system pages may be
   auto-updated; rationale, decisions, and in-flight work items get a staleness flag, never
   an automated rewrite.

## Zones

| Zone | Pushed | Holds |
|---|---|---|
| `systems/` | yes | Current-state pages per area (`systems/<area>/<slug>.md`, optionally one topic level deeper `systems/<area>/<topic>/<slug>.md`), plus `cross-cutting/`. |
| `reference/` | yes | Evergreen how-tos and lookups not tied to one system's architecture. |
| `decisions/` | yes | Append-only decision records with written rationale and provenance. |
| `archive/` | yes | Finished work: completed vault epics moved whole. Frozen. |
| `work/` | **no** | All in-progress work: epics, designs, tasks, notes, handovers. |
| `_meta/` | yes | This schema, `WRITING.md`, `vault.json`, `templates/`, `diagrams/`, and `mcp.yaml` (the project's MCP servers, without secrets). |

Nothing else is allowed at the vault root except `README.md`, `Home.md`, `AGENTS.md`,
`CLAUDE.md`, `.gitignore`, `.github/`, `.obsidian/`, and `Excalidraw/`.

### `work/` layout

```text
work/
├── _inbox/                 # default location for new notes; triage, keep near-empty
├── _tasks/<slug>.md        # standalone tasks and bugs that belong to no epic
└── <epic>/
    ├── <epic>.md           # manifest — named after the folder, so its link is unique
    ├── design/<slug>.md    # spec / LLD / design direction / proposal; plans
    ├── tasks/<id>-<slug>.md
    ├── notes/<slug>.md     # findings, probes, audits, test plans, discussions, reviews, research
    └── handover/<slug>.md
```

- **The epic is the unit of work.** Sub-epics are sibling folders setting `parent:`; never nest epics.
- **Tasks are flat.** Status lives in frontmatter only — no status folders.
- **Bugs are tasks** with `kind: bug`.

## Naming

- **kebab-case, no dates in file names.** Dates live in `created` / `updated` frontmatter.
- **Tasks** are `<id>-<slug>.md` (`01-…`, `02-…`, or epic-local `h1-…`).
- `archive/` is exempt so historical links continue to resolve.

## Status vocabularies

- **epic**: `active` -> `paused` -> `done`
- **spec**: `draft` -> `review` -> `frozen` -> `superseded`
- **plan**: `draft` -> `active` -> `done` -> `superseded`
- **task**: `backlog` -> `active` -> `blocked` -> `done`
- **decision**: `accepted` -> `superseded`
- **system / reference**: no status — freshness comes from `last_validated_commit` + `ttl_days`
- **note / handover**: no status — dated records

## Lifecycle rules

**Epic completion is a merge step, not just a folder move.** When an epic finishes:
1. Fold its outcomes into the relevant `systems/` pages (what is true *now*).
2. Extract decisions with written rationale into `decisions/` with self-contained provenance.
3. Set the epic's `status: done` and move `work/<epic>` to `archive/<epic>` via `move`.
4. Update the spec's and plan's `status`.

## Navigation rules

`Home.md` is the vault navigation root. Every page in `systems/` and `reference/` must be
reachable from `Home.md` through resolved wikilinks. Pages in pushed zones must never link
into `work/`.

## Code audit assertions

`system` and `reference` pages declare safe `audit_assertions` in frontmatter:
- `path_exists` — a source file or directory must exist.
- `glob_matches` — a source-relative glob must match at least one file.
- `file_contains` — a source file must match a regular expression.
