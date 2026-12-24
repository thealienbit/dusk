from dusk.agentcontext.feature import Feature

FEATURE = Feature(
    title="The project's own MCP servers",
    summary="tools a project adds, such as an issue tracker, named `<server>__<tool>`.",
    guide="""\
A project can add MCP servers of its own, such as an issue tracker or a database. You get their tools
through Dusk, named `<server>__<tool>`. The MCP instructions list the ones this project has.""",
    limits=("Only the user approves an MCP server, logs in to it or enters a secret. Give them the command.",),
)
