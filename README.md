# dusk

Multi-project documentation vault CLI, user-level MCP server, deterministic drift auditor, Excalidraw diagram engine, and localhost web browser.

## Core model

Every project vault follows a strict, editor-independent three-zone Markdown + YAML frontmatter + `[[wikilinks]]` contract (`_meta/vault.json` & `_meta/SCHEMA.md`):

- **Current state (pushed):** `systems/` and `reference/` — source-backed docs with `source_repo`, `source_paths`, `last_validated_commit`, `ttl_days`, and declarative `audit_assertions`.
- **History (pushed, immutable):** `decisions/` (append-only) and `archive/` (frozen completed epics).
- **In-progress work (local, gitignored):** `work/<epic>/{<epic>.md, design/, tasks/, notes/, handover/}`, plus `work/_inbox/` and `work/_tasks/`.

## Quickstart

```bash
# Install locally in editable mode or with uv tool
uv tool install --editable /path/to/dusk

# Start a new project vault (stored under ~/.dusk/vaults/<project>)
cd /path/to/your-repo
dusk init

# Or attach an existing vault / specify a custom vault location
dusk init my-project --vault-path /path/to/existing-or-new-vault --source api=/path/to/api

# List registered projects
dusk projects list

# Launch the localhost web UI
dusk ui

# Run drift audit
dusk audit my-project
dusk audit my-project --full --format json

# Build / check / render Excalidraw diagrams
dusk diagram list my-project
dusk diagram check my-project
dusk diagram build my-project
dusk diagram render my-project <module> /tmp/preview.png
```

## User-level MCP server

Register `dusk` once at user level so every agent session across all repositories shares one multi-project vault server:

```bash
claude mcp add dusk -s user -- uv run --directory /path/to/dusk dusk mcp
# Or print ready-to-use config snippets:
dusk mcp config
```

In an agent session, call `list_projects` and `select_project` (by project slug or working directory `path`), then use:
- **Vault:** `list`, `read`, `search`, `query`, `links`, `create`, `update`, `move`
- **Audit:** `audit`, `refresh_queue`
- **Diagrams:** `diagram_list`, `diagram_check`, `diagram_build`, `diagram_render`
