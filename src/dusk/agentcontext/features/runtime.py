from dusk.agentcontext.feature import Feature, Step

FEATURE = Feature(
    title="Runtime: the project's running services",
    summary="one shared set of running services, each on one git worktree at a time.",
    guide="""\
One shared set of services, described in `_meta/runtime.yaml`. Each service runs from one git worktree
at a time and can be switched to another. The user tests at the same address whichever worktree runs.
Env files are shared between worktrees, and packages can be.
- `runtime_status`: what is running, and from which worktree.
- `runtime_logs`: a service's log. Read it before you guess at the cause of a failure.
- `runtime_manifest`: how the services are set up, with notes on shared packages.

These tools only read. The user starts and switches services, in Runtime or with `dusk run`.""",
    tools=("runtime_status", "runtime_logs", "runtime_manifest"),
    steps={
        Step.SHOW: "Use the shared runtime if the project has one, not a server of your own. If `runtime_status` "
        "shows a service on another worktree, ask the user to run "
        "`dusk run switch <service> <worktree> --group -p <project>`. Check `runtime_logs` afterwards.",
    },
    limits=(
        "Do not start, stop or switch services yourself. Someone may be using them from another worktree.",
        "Packages may be shared between worktrees. Read the notes in `runtime_manifest` before you install any.",
    ),
    rules=(
        "You may edit `_meta/runtime.yaml`. List each service below everything in its `depends_on`, because "
        "services start in that order. Then call `runtime_manifest` and fix the `errors` it returns.",
    ),
)
