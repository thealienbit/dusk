"""What Dusk tells agents about itself, and how it wants them to work.

Each Dusk feature describes itself in one file under `features/`. `guide.py` joins them into
the full guide and the shorter MCP instructions, and `launch.py` hands the guide to an agent
as it starts. `rules.py` reads the rules a project adds. `tests/test_agentcontext.py` fails
when an MCP tool is missing from the guide.

To add a feature:
1. Write `features/<name>.py` with a `FEATURE`.
2. Add it to `FEATURES` in `features/__init__.py`.
"""
