from dusk.agentcontext.feature import Feature

FEATURE = Feature(
    title="Projects",
    summary="each has its own vault, repositories and runtime.",
    guide="""\
Dusk can hold several projects. Each has a vault, one or more repositories and a runtime. The project of
the folder you started in is selected for you. `list_projects` shows the others, and `select_project`
moves you to one. `dusk_guide` returns this guide, and the rules of the selected project if it has any.""",
    tools=("list_projects", "select_project", "dusk_guide"),
)
