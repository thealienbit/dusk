from dusk.agentcontext.feature import Feature

FEATURE = Feature(
    title="Autonomous agents",
    summary="instructions the user saves, to run as an agent again and again.",
    guide="""\
Work the user hands to an agent again and again, such as a security review, can be saved as an autonomous
agent. It has a name, a one-line description, instructions, an agent CLI and a folder to work in.

Design one by asking the user what it should do and what it must not do without asking. Show them every
setting, and save it with `create_background_agent` once they agree. `list_background_agents` shows the
saved ones, and `update_background_agent` changes one. Only the user runs them, on the project's
Autonomous agents page. During a run, the agent says how it goes with `report_agent_run`.""",
    tools=(
        "create_background_agent",
        "list_background_agents",
        "update_background_agent",
        "report_agent_run",
    ),
    limits=("Save or change an autonomous agent only after the user agrees to its settings.",),
)
