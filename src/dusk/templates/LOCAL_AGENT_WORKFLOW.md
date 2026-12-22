# Local Documentation Refresh

Use this workflow from an agent session to refresh `systems/` and `reference/` pages
from `main` of each registered source repository.

## Persistent state

Each `system` and `reference` page's `last_validated_commit` is the durable state for
that page.

## Bootstrap

Run `refresh_queue(full=True)` (or `dusk audit <project> --full --format json`) to queue
every source-backed page with its `source_paths` and tracked files in scope.

## Incremental loop (max 5 passes)

Read [`WRITING.md`](WRITING.md) first. It says how pages should read.

1. Run `refresh_queue()` and inspect every drift finding.
2. Read the actual code changes from `last_validated_commit` to `target_commit`. Read
   the code that does the work, not only the top of each file.
3. Search `work/` and `archive/` for the epic, plan or notes behind the change. They
   explain why it was made. They may be out of date, so the code decides what is true.
4. Update the affected `systems/` or `reference/` page via `update`. Rewrite the
   section so it still reads well. Do not add clauses to existing sentences.
5. Advance `last_validated_commit` only after verifying the code.
6. Repeat until the queue is empty (or stop after 5 passes and report remaining drift).
