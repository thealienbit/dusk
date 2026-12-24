"""Gives agents the MCP servers a project lists in its vault, through Dusk's own MCP server.

Layout:
    manifest.py    reads, checks and edits `_meta/mcp.yaml`
    secrets.py     the values behind `${NAME}`, kept in <DUSK_HOME>/mcp/<project>.env
    store.py       approvals and saved tool lists, in Dusk's database
    connection.py  starts a server, calls its tools and starts it again after a failure
    servers.py     what the CLI does with them: add, approve, check, remove
    server.py      the MCP server agents see: Dusk's tools plus the project's
"""
