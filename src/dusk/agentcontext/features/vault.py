from dusk.agentcontext.feature import Feature, Step

FEATURE = Feature(
    title="Vault: the project's memory",
    summary="docs, designs, tasks and decisions that outlive this conversation.",
    guide="""\
Markdown pages that outlive this conversation. Use it to learn what is known and to record what is
decided.
- `work/<epic>/`: work in progress. The epic page gives the goal, the scope and the list of tasks.
  Around it are `design/`, `tasks/`, `notes/` and `handover/`. A bug is a task with `kind: bug`.
- `work/_tasks/`: tasks that belong to no epic.
- `systems/` and `reference/`: how things work today, tied to the source files they describe.
- `decisions/`: what was chosen, and why.
- `archive/`: finished epics.

Find pages with `search`, `query`, `list` and `links`, and open one with `read`. `project_status` shows
the active epics. Change pages with `create`, `update` and `move`, not by editing the files.
`audit` and `refresh_queue` find pages that no longer match the code.""",
    tools=(
        "search", "query", "list", "links", "read", "create", "update", "move",
        "project_status", "audit", "refresh_queue",
    ),
    steps={
        Step.UNDERSTAND: "`search` the vault for earlier designs, decisions and open work. If a page and the code "
        "disagree, say so.",
        Step.RECORD: "Work with several tasks gets an epic in `work/`, with its design and tasks. Update an epic "
        "that already covers it. A single task goes in `work/_tasks/`. A quick fix, or an idea still under "
        "discussion, gets no page.",
        Step.BUILD: "Set the task's status to active, and keep its session log and the epic current. If you stop "
        "partway, write a handover.",
        Step.FINISH: "Set the task to done. Once the change is merged, update the `systems/` pages it affects and "
        "record lasting decisions. Suggest archiving a finished epic.",
    },
    limits=("Leave publishing docs with `dusk push` to the user.",),
    rules=(
        "Read `_meta/WRITING.md` in the vault before you write a page. Write for a developer who is new to the "
        "project: one idea per sentence, plain words, and only what the code confirms.",
        "Pass the `hash` from `read` as `expected_hash` to `update` and `move`, so you don't overwrite "
        "someone's edits.",
        "When you update a page, rewrite the section so it still reads well. Do not append clauses.",
        "One page, one job: link to the page that covers a topic instead of repeating it.",
        "Put nothing new in the vault root.",
        "`archive/` is frozen. In `decisions/`, only `superseded_by` can change.",
        "Pages in `systems/`, `reference/`, `decisions/` and `archive/`, and `Home.md`, may not link into `work/`.",
    ),
)
