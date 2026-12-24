"""Every feature agents are told about, in the order they read them."""

from dusk.agentcontext.feature import Feature
from dusk.agentcontext.features import background_agents, diagrams, mcp_servers, projects, runtime, vault

FEATURES: tuple[Feature, ...] = (
    vault.FEATURE,
    runtime.FEATURE,
    diagrams.FEATURE,
    background_agents.FEATURE,
    mcp_servers.FEATURE,
    projects.FEATURE,
)
