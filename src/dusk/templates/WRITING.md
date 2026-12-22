---
type: meta
created: {{TODAY}}
updated: {{TODAY}}
---

# Writing guide: how pages in this vault should read

Read this before you write or edit a page. [`SCHEMA.md`](SCHEMA.md) says where a page
goes and what frontmatter it needs. This guide says how the text should read.

## Who you are writing for

Write for a developer who is new to the project. They are smart and willing to read,
but they have not seen the code and do not know the project's vocabulary. They want to
understand how something works, not to see every function listed.

## Rules

1. **One idea per sentence.** Aim for under 25 words. If a sentence needs three commas
   and an "and", split it.
2. **Use a list for more than three things.** Do not pack a list into a sentence.
3. **Say what it does before where it lives.** Explain the behaviour first, then name
   the file.
4. **Name the file, not every function.** Give the path once. Mention a function only
   when the reader must call it or search for it. Leave signatures, arguments and
   defaults to the code.
5. **One page, one job.** If another page already covers something, link to it. Do not
   repeat it. An overview page links to the command reference; it does not list every
   command.
6. **Use plain words.** Do not stack modifiers, as in "contract-enforcing, audit-gated
   Git sync layer". Say what the thing does in a full sentence.
7. **Explain a term the first time you use it.** If the project has a name for
   something, say what it means in a few words.
8. **Stay exact.** Plain does not mean vague. Keep the real command, path, value and
   error message. Put them in `code` formatting.
9. **Say why.** If something is built in an unusual way, give the reason in one
   sentence.
10. **Leave out what the reader will not use.** A page does not need to cover every
    case the code handles.

## Shape of a page

- Start with two or three sentences that say what the thing is and what it is for. A
  reader who stops there should still know whether this is the page they need.
- If the template has a "What it is" section, that section is the start. Do not add
  an introduction above it.
- Keep a paragraph to one topic and at most five sentences.
- Use a table for lookups, such as options, commands or status values.
- Use a diagram when the order or the connections matter. Do not repeat the diagram in
  a paragraph below it.
- Give each heading a name that says what the section covers.
- Keep the sections the template gives you. Add a section only when the content fits
  none of them.

### Links in tables

Do not put a link with a display name, such as `[[folder/page|Name]]`, in a table. The
`|` ends the table cell, and Dusk cannot read the escaped form `\|`. Use a list
instead, or a link with no display name.

## Where to find the facts

Read the code you describe. Read the parts that do the work, not only the top of each
file. Write only what you have checked.

When you document a change, also look in `work/` before you write. Search for the
epic, spec, plan, tasks and notes that led to it. Finished epics are in `archive/`.

These pages tell you how we got here:

- what problem the change was meant to solve
- which approaches were tried, and why they were dropped
- why this approach was chosen

Treat them as background, not as fact. A plan is written before the code, and the
feature may have taken a different path. Parts may never have been built.

The code decides what is true. Check every statement against the code before it goes
on the page. If `work/` and the code disagree, write what the code does.

Use what you learn in two ways:

- On a `system` or `reference` page, give the reason in a sentence or two. Do not
  retell the history.
- If the reasoning is worth keeping, write a page in `decisions/`. It should stand on
  its own, because `work/` is not pushed.

Do not link from a pushed page into `work/`. The vault refuses it.

## When you update a page

Rewrite the section so it still reads well. Do not add a clause to an existing
sentence each time the code changes. If a section has grown into a list of functions,
cut it back to what the reader needs.

## By page type

| Type | What the reader wants | Keep out |
|---|---|---|
| `system` | How it works today and how the parts connect | Function signatures, history, plans |
| `reference` | A fact or a step to follow, found quickly | Explanation of the design |
| `decision` | What was chosen, what else was considered, and why | Implementation detail |
| `spec`, `plan` | What will be built and in what order | Text copied from system pages |
| `task` | What to do and how to know it is done | Background the epic already gives |
| `note`, `handover` | What was found, what is left, what to do next | A log of every step taken |

## Examples

### An opening paragraph

Before:

> The vault engine is Dusk's storage, parsing, contract-enforcement, registry,
> scaffolding, and audit-gated Git sync layer. It guarantees that every read, search,
> query, create, update, move, and push operation obeys `_meta/vault.json` and uses
> atomic file writes without requiring external YAML or database libraries.

After:

> The vault engine reads and writes the pages in a vault. Every change goes through it,
> so every change is checked against the rules in `_meta/vault.json`.
>
> It writes each file in one step, so a crash cannot leave a page half written. It
> needs no database and no YAML library.

### A section that lists functions

Before:

> `add_source(..., branch="main", remote="origin")` and
> `set_source_branch(slug, repo_name, branch, remote=None)` manage tracked branch
> metadata, while `match_path(target)` selects the most specific registered vault or
> source checkout containing a filesystem path, and also recognises paths inside a
> source's linked git worktrees.

After:

> Each source repository has a tracked branch, which is `main` unless you change it.
> Pages are checked against that branch.
>
> Given a folder, the registry can tell which project it belongs to. This also works
> for a folder inside a git worktree. The code is in `src/dusk/registry.py`.

## Before you save

Read the page once as the reader described above. Then check:

- Can you read each sentence aloud in one breath?
- Does the opening say what the thing is, in words a newcomer knows?
- Is every list of four or more things a real list or a table?
- Does every function name on the page earn its place?
- Does the page repeat something another page already covers?
- Have you checked each statement against the code?
- Did you rewrite the section you changed, or only add to it?
