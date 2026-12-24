"""The steps for setting up a project in Dusk, which the "Setup Dusk" button asks an agent to follow.

Agents read it only when asked, with `dusk_guide(topic="setup")`, so it is not part of the guide
that every session gets. What the user allows is in the button's prompt: an agent takes permission
from the user, not from a tool.
"""

from __future__ import annotations

SETUP = """\
# Set up Dusk for project `<slug>`

The user wants to open this project in Dusk and start using it: docs, running services, drawings and first
tasks. They will judge Dusk by what you write, so a few correct pages beat many thin ones. Write only what
the code confirms.

Do the steps in order. The project may be partly set up already: fill the gaps, and never overwrite or
duplicate what is there.

## 1. Survey
Do this yourself, because the subagents depend on it.
1. Call `project_status`, `runtime_manifest`, `runtime_status` and `diagram_list`, and `list` the vault.
2. If the project has no repository, stop. Ask the user to link one in Sources, or with
   `dusk projects add-source <slug> NAME=PATH`.
3. Read `_meta/WRITING.md` and `_meta/SCHEMA.md` in the vault.
4. Read each repository: its README, package files, compose files, env examples, migrations or models, entry
   points, and routes or pages. Describe the tracked branch, because `audit` compares pages with it.
5. Choose one to five areas for `systems/`, one per main part of the system. Add each missing one with
   `dusk projects add-area <slug> AREA`.
6. Write a brief of one page at most: the repositories, what each part does, its command and port, where data is
   stored, the most important flow, whether there is a UI, and what you could not find out.

If the repositories hold little code, tell the user and set up only what is real.

## 2. Divide the work
Start one subagent for each part below, all at the same time.
- Use a mid-size model, such as Sonnet in Claude Code. The parts need care, but not your largest model.
- Give each one the brief, the folders of the repositories, the full text of its part, and the rules below.
- If you cannot start subagents, do the parts yourself in this order.

Rules for every subagent:
- Call `select_project` with `<slug>` first. Read `_meta/WRITING.md` before writing a page.
- Write only the files of your own part. Do not write in `work/`, change the repositories, start services or
  start subagents.
- Never print, quote or write down a secret.
- Report what you created, what you left out and why, and real problems you noticed in the code, with file and
  line. The first tasks come from these.

### Part: docs
- `systems/`: one page per area, about what it does, how it works and what others depend on. With several areas,
  add one page in `cross-cutting` about how they work together.
- `reference/`: how to install, run and test the project locally. Say that `dusk run up -p <slug>` starts it all, and
  that an env file Dusk has linked is shared: copying an example over it replaces everyone's values. Add a second
  page only for something people will look up often, such as what each environment variable is for.
- `decisions/`: only choices whose reason is written in the repository. Often there are none.
- Give each system and reference page its `source_repo`, `source_paths`, two or three `audit_assertions`, and the
  tracked branch's latest commit as `last_validated_commit`.
- List the new pages in `systems/overview.md` and `reference/overview.md`. Then run `audit` and fix your pages.

With more than three areas, split this part between two subagents. Only one of them edits the overview pages.

### Part: runtime
Write `_meta/runtime.yaml` in the vault with your file tools, then create the shared env files. This example is for
one repository, linked as `app`, with a backend and a frontend:

```yaml
version: 1
shared:
  envs:
    backend.env:
      source: app
      template: backend/.env.example
      description: Database and API settings
infra:
  db:
    source: app
    start: docker compose up -d db
    stop: docker compose stop db
    port: 5432
services:
  api:
    source: app
    workdir: backend
    command: uv run uvicorn app.main:app --port ${PORT}
    port: 8000
    health_url: http://127.0.0.1:8000/health
    depends_on: [db]
    switch_group: app
    links:
      backend/.env: env:backend.env
  web:
    source: app
    workdir: frontend
    command: npm run dev -- --port ${PORT}
    port: 5173
    depends_on: [api]
    switch_group: app
    env:
      API_URL: http://127.0.0.1:8000
```

- `source` is the name of a linked repository, and `workdir` a folder in it.
- An infra `start` command must finish, as `docker compose up -d` does. A service's `command` must keep running, so
  never put it in the background.
- Use the project's own development commands, and the ports they really use. Give a `health_url` only if the
  address exists. A worker without a port needs neither.
- `links` puts a shared file where the app reads it. The path starts at the top of the repository, not at `workdir`.
- List each service below everything in its `depends_on`. Services in one `switch_group` change worktree together.
- Mark what the app can run without as `optional: true`.
- Call `runtime_manifest` and fix its `errors`.

Then the env files:
1. `runtime_manifest` lists the `shared_envs`. Leave alone any that already exist.
2. Create the others with `dusk run env init -p <slug>`. They start as copies of their templates, outside git.
3. If the repository has a real env file for one you just created, copy that file over it without opening it.
   `dusk run env path NAME -p <slug>` prints where the shared one is. Leave the original where it is.
4. To see which variables a file has, print only their names:
   `grep -oE '^(export )?[A-Z][A-Z0-9_]*=' FILE`. Report the ones that still need a value.

### Part: drawings
Call `diagram_guide` first. Write one module for each of these, with names from the code and at most about 12 boxes:
- `architecture`: the parts of the system and what talks to what, with `columns_arch`.
- `database`: the real tables and their relations, with `er_schema`. Skip it if there is no database. If there are
  more than 25 tables, draw the most important area.
- One module named after the most important flow, with `sequence_flow` or `swimlane_flow`.

Run `diagram_check` with `modules` set to your module. Then call `diagram_render` for that module, look at the
picture, and fix what is hard to read. Do not edit `diagrams.json` or call `diagram_build`: another part has
drawings too, so the main agent does both.

### Part: UI
Skip this part if the project has no UI. Otherwise call `diagram_guide` and follow its `ui_design`.
- `tokens.css`: the colors, fonts and spacing the app really uses.
- Three to five components that exist in the code, and that one existing page uses.
- That page as a screen built from them, true to the code, with made-up data.
- Two modules: `ui_components` shows the components side by side, and `ui_` plus the page's name shows the page
  with `ui_screens`.

Check and render them as in the drawings part. Leave `diagrams.json` and `diagram_build` to the main agent.

## 3. Put it together
Do this yourself.
1. Read what the subagents wrote, and compare commands, ports and table names with the code. Fix what is wrong.
2. Add the drawings to `diagrams.json`, keeping its entries. For each, run `diagram_check`, look at the picture from
   `diagram_render`, and finish with `diagram_build`.
3. Create one epic in `work/` for a useful next improvement, based on the problems the survey and the subagents found.
   Fill in its goal, scope and acceptance criteria. Say at the top that it is a suggestion from the setup, which the
   user can change or delete.
4. Give it three to five tasks, and list them in the epic. Each should fit one agent session, name the files involved
   and have acceptance criteria that can be checked. Add one or two standalone tasks in `work/_tasks/`.
   All start as `backlog`. Use `kind: bug` only for a bug you confirmed in the code.
5. Run `audit` and fix the findings on new pages. Report findings on older pages, and leave those pages alone.

## 4. Start the services
You normally leave services to the user. Setup is the exception, if the user's request says you may start them.
1. Call `runtime_status`. If a service already runs, or another program uses its port, leave it alone and tell the user.
2. Look at where the env files point, printing only host names. If a database or API looks like production, ask before
   starting anything that uses it. Never run migrations or seed data against a database that is not local.
3. Ask the user about everything that is still open, in one message: secrets without a value, a Docker that is not
   running, and any env file in a repository that has to make room for the link to the shared one.
4. Install missing packages with the project's own lockfile command, such as `npm ci` or `uv sync`.
5. Run `dusk run up -p <slug>`. It can take minutes, so allow a long time limit. Never pass `--replace-external`.
6. If it stops at a real env file and the user agreed to move it, run the command from the error, then step 5 again.
7. If a service fails, read `runtime_logs`, fix the cause in `runtime.yaml` and run step 5 again. It leaves running
   services alone. If the cause is in the project's code, or two fixes did not help, stop and report it.
8. Open each `health_url` or address yourself, and check `runtime_logs` for errors.

If something the user must do blocks one service, start the others with `--service NAME`.

## 5. Show the user
End with a short summary:
- What was created, as a table: what it is, and where to open it in Dusk (Docs, Diagrams or Runtime).
- What is running, with the address of each service, and `dusk run down -p <slug>` to stop it all.
- What needs the user: missing values, parts you skipped and why, and anything you are unsure about.
- Three things to try next, specific to this project. For example: open the page about its main area, ask an agent
  to work on the first task, or run a service from another worktree in Runtime.

Say plainly what failed or was not checked. Do not commit in the repositories or publish the docs.
"""


def setup_guide(slug: str) -> str:
    return SETUP.replace("<slug>", slug)
