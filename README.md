# Dusk

A local workspace for building software with coding agents. Dusk brings your project's docs, source code, running services and agent sessions into one place, across all your repositories and git worktrees.

It runs on your machine as a web UI, a CLI, an MCP server and a macOS desktop app.

## Features

### Review and edit code
- Browse every linked repository and switch between its git worktrees.
- Review changes in split or inline diffs, against `HEAD` or the branch you track.
- Views refresh as files change, so you can follow an agent's work.
- Read code in the built-in viewer, or edit it in embedded Neovim with your own config.

### Run services from any worktree
- Describe your services and infrastructure once in `_meta/runtime.yaml`.
- Start, stop and restart them, and follow their logs, from the UI or CLI.
- Switch a service to another worktree with one command.
- Share `.env` files between worktrees. They are stored outside your repositories.

### Work with coding agents
- Run Claude Code, Codex, Cursor Agent, OpenCode, Antigravity or a plain shell in terminal tabs.
- Start each session in the repository or worktree you choose, and reopen past agent sessions.
- Write prompts in a text box with no typing lag, and point to files with `@`. `Alt+I` switches to the agent's own input.
- Give agents access to your docs, audits, diagrams and service logs over MCP.

### Keep docs in step with code
- Store docs as Markdown with YAML frontmatter and `[[wikilinks]]`.
- Link each page to the source files it describes. `dusk audit` reports pages whose source has changed.
- `dusk push` refuses to publish docs until the audit passes.
- View Mermaid diagrams, and create, edit, check and render Excalidraw drawings.

### Use the keyboard
- Neovim-style leader keys and tmux-style terminal keys. Press `?` in the UI for the full list.

## Install

Requires macOS or Linux, Python 3.11+, git and [uv](https://docs.astral.sh/uv/).

```bash
uv tool install git+https://github.com/thealienbit/dusk.git@main
```

On a Mac, install and open the desktop app next. The first run downloads Electron, about 120 MB:

```bash
dusk app
```

On Linux, or to use your browser instead, run `dusk ui --open`.

To move to the latest version, run `dusk upgrade`, then quit and reopen the app, or restart `dusk ui`. `dusk --version` shows the commit you have.

Optional: Neovim for editing, Chrome or Chromium for rendering diagrams to PNG, and any agent CLIs you want to use.

## Quickstart

```bash
cd /path/to/your-repo
dusk init          # create a project and link this repository
dusk ui --open     # open http://127.0.0.1:4173
```

Link more repositories, or attach an existing vault:

```bash
dusk projects add-source my-project web=/path/to/web --branch main
dusk init my-project --vault-path /path/to/vault --source api=/path/to/api
```

To fill a new project, start an agent in it and click **Setup Dusk**, then press Enter. The agent writes the first docs, drawings and tasks, sets up `_meta/runtime.yaml` and the shared env files, and starts the services.

To edit code in the UI, choose Neovim in **Settings**. The default viewer is read-only.

## Desktop app

`dusk app` installs the app in `~/Applications`. After that you can also open it from the Dock or Spotlight.

- It shows the same UI as the browser, and both can be open at once.
- If Dusk is not running, the app starts it, so you don't need to keep a terminal open. If `dusk ui` is running, the app connects to it.
- Closing the window hides it and leaves agents running. Quitting stops the server if the app started it, and asks first if terminals are open.
- You can run `dusk upgrade` while the app is open. The new version is used after you quit and reopen it.

## Running services

Create `_meta/runtime.yaml` in the project's vault:

```yaml
version: 1
shared:
  envs:
    api.env:
      source: api
      template: .env.example
infra:
  postgres:
    source: api
    start: docker compose up -d db
    stop: docker compose stop db
    port: 5432
services:
  api:
    source: api
    command: uv run uvicorn app.main:app --port ${PORT}
    port: 8000
    health_url: http://127.0.0.1:8000/health
    links:
      .env: env:api.env
```

`source` is the name of a linked repository. `links` symlinks a shared file into whichever worktree is running, and never overwrites a real file.

```bash
dusk run validate               # check the manifest
dusk run env init               # create shared .env files from templates
dusk run up                     # start infrastructure and services
dusk run status
dusk run switch api feat/login  # run api from another worktree
dusk run logs api -f
dusk run down --infra           # stop everything
```

Run these inside a linked repository, or add `-p my-project`.

## Connecting agents over MCP

Register Dusk once and it works in every repository:

```bash
claude mcp add dusk -s user -- dusk mcp
dusk mcp config    # print config for other MCP clients
```

| Area | Tools |
|---|---|
| Guide | `dusk_guide` |
| Projects | `list_projects`, `select_project`, `project_status` |
| Docs | `list`, `read`, `search`, `query`, `links`, `create`, `update`, `move` |
| Audit | `audit`, `refresh_queue` |
| Diagrams | `diagram_guide`, `diagram_list`, `diagram_check`, `diagram_build`, `diagram_render` |
| Runtime (read-only) | `runtime_manifest`, `runtime_status`, `runtime_logs` |

An agent in a linked repository, one of its worktrees or the vault starts on that project. Elsewhere, it calls `select_project` first. The MCP tools can read service status and logs, but can't start, stop or switch services.

### What agents are told

Dusk tells agents what its features are, when to use them, and how to work with you. Claude Code and Codex get this when you start them in Dusk. Every agent with the `dusk` server gets a shorter version, and can read the rest with `dusk_guide`.

To add rules for one project, write them in `_meta/agents.md` in its vault. Claude Code and Codex sessions started in Dusk get them at the start. Every other agent is told to read them with `dusk_guide`.

The text is in `src/dusk/agentcontext/`, with one file per feature. When you add or change a feature, update its file. A test fails if an MCP tool is missing.

### Adding a project's own MCP servers

A project can have MCP servers of its own, such as an issue tracker or a database. Add them to Dusk once, and every agent that works in the project's folders gets their tools through the `dusk` server it already has.

In the UI, open the **Project** menu and choose **MCP servers** to add, approve, log in to and check them. To do the same from a terminal:

```bash
dusk mcp add tickets --url https://mcp.example.com/mcp --header 'Authorization: Bearer ${TICKETS_TOKEN}'
dusk mcp add database --command 'npx some-db-server' --env 'DATABASE_URL=${DATABASE_URL}' --hide drop_table
dusk mcp add linear --url https://mcp.linear.app/mcp
dusk mcp secret TICKETS_TOKEN   # asks for the value
dusk mcp approve tickets        # shows the settings, then connects
dusk mcp login linear           # log in again, if a login expired
dusk mcp list                   # what works, and what needs doing
dusk mcp check                  # test approved servers and update their tool lists
```

Run these inside a linked repository, or add `-p my-project`. Agent sessions that are already open need a restart.

- **Tool names:** agents see `tickets__search`, for the tool `search` of the server `tickets`.
- **Sharing:** the list is `_meta/mcp.yaml` in the vault, so `dusk push` shares it. Write secrets there as `${NAME}`.
- **Secrets:** their values stay on your computer, in `~/.dusk/mcp/<project>.env`.
- **Logins:** if a server asks for a login, `approve` opens your browser. Each project has its own, saved in `~/.dusk/mcp/oauth.sqlite3`. `dusk mcp logout` deletes it.
- **Approval:** each person approves a server before agents can use it. If its settings change, for example after `dusk pull`, its tools are off until you approve it again.
- **Starting:** a server starts when an agent first calls one of its tools, in the folder the agent works in.

If you allow every `dusk` tool in an agent's permissions, that includes these tools.

Some services, such as GitHub and Slack, only accept logins from apps registered with them by hand, which Dusk does not support. Use an access token if the service offers one. Resources, prompts and servers that ask you questions are not passed on.

## How docs are organised

| Folder | Contents | Shared through git |
|---|---|---|
| `systems/`, `reference/` | Current state, linked to source code | Yes |
| `decisions/` | Append-only decision records | Yes |
| `archive/` | Completed work, frozen | Yes |
| `work/` | Epics, designs, tasks and notes in progress | No, local only |

```bash
dusk audit my-project           # find broken links and outdated pages
dusk pull my-project
dusk push my-project -m "docs: update API overview"
```

Each vault's `_meta/SCHEMA.md` has the full rules.

## CLI overview

| Command | Purpose |
|---|---|
| `dusk init` | Create a project or attach a vault |
| `dusk projects` | Manage projects, linked repositories and tracked branches |
| `dusk app` | Install and open the desktop app (macOS) |
| `dusk ui` | Open the web UI |
| `dusk run` | Manage services, worktrees, logs and shared envs |
| `dusk audit` | Check docs against source code |
| `dusk git`, `dusk pull`, `dusk push` | Configure and sync the docs vault |
| `dusk diagram` | List, check, build and render Excalidraw drawings |
| `dusk mcp` | Run the MCP server, or manage a project's own MCP servers |
| `dusk upgrade` | Upgrade to the latest version (also `dusk --upgrade`) |

Add `--help` to any command for its options.

## Data and security

Dusk keeps its data in `~/.dusk`. Set `DUSK_HOME` to move it.

The web UI has no login and can open terminals on your machine. It listens on `127.0.0.1` by default, so don't expose it to a network with `--host`.

## Development

```bash
git clone https://github.com/thealienbit/dusk.git
cd dusk
uv sync --extra dev
uv run pytest
uv run dusk ui     # run this checkout instead of the installed version
uv run dusk app    # install a separate "Dusk Dev" app: port 4174, data in ~/.dusk-dev
dusk app --url http://127.0.0.1:5173    # show a running dev server in its own window

cd frontend
npm install
npm run dev        # expects `dusk ui` to be running
npm test
npm run build      # updates src/dusk/ui/static
```
