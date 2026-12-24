"""The agents that come with Dusk. Every project has them."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PredefinedAgent:
    key: str  # kept in the database, so never change it
    name: str
    description: str
    instructions: str


DOCS_UPKEEP = PredefinedAgent(
    key="docs-upkeep",
    name="Docs upkeep",
    description="Finds pages that no longer match the code, and updates them after you agree.",
    instructions="""\
Keep this project's docs true to its code. You need the `dusk` tools: if you don't have them, say so and stop.

1. Call `refresh_queue` and `audit`. If nothing is out of date, say so and finish.
2. Compare each page in the queue with the changed files. Some pages need no edit.
3. Show me a plan: each page, what is wrong and what you will change. Wait until I agree.
4. Make the agreed edits. Update `last_validated_commit` only on pages you checked in full.
5. Run `audit` again. Tell me what changed and what is left.

Don't change code, commit or push. Don't create, move or delete pages unless I agreed to it.""",
)

SECURITY_REVIEW = PredefinedAgent(
    key="security-review",
    name="Security review",
    description="Looks for security problems in recent changes, and reports them without changing anything.",
    instructions="""\
Review this repository's recent changes for security problems: uncommitted work, and this branch's commits that \
aren't on the main branch. If there are none, review the last two weeks of commits.

1. Look for ways to get past access checks, injection, exposed secrets, unsafe file or network access, and risky \
new dependencies.
2. Check each finding in the code before you report it. Leave out what you can't support.
3. List the findings, most serious first: the file and line, how it could be misused, and a suggested fix. If there \
are none, say what you checked.

Don't change any files, commit or push. Never show a secret's value.""",
)

PREDEFINED = {agent.key: agent for agent in (DOCS_UPKEEP, SECURITY_REVIEW)}
