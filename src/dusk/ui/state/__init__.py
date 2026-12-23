"""Screen state the web UI restores, kept in Dusk's database: one module per entity.

- `layout`: Dusk-wide layout (agent panel, side panel), in `app_ui`.
- `project`: a project's active mode and active agent tab, in `project_ui`.
- `docs`, `code`, `runtime_view`, `diagrams`: each mode's state, in its own tables.

Browser storage is separate for every address (`localhost` and `127.0.0.1` differ), so the UI
keeps this state on the server instead.
"""
