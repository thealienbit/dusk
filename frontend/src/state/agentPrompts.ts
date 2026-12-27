/**
 * Asks an agent to design an autonomous agent with the user. It is one line, because an agent
 * without the prompt box would submit the text at a line break.
 */
export function designAgentPrompt(slug: string): string {
  return (
    `Help me design an autonomous agent for project "${slug}". ` +
    "Ask me what it should do, which folder it works in, which CLI runs it, and what it must not do without asking. " +
    "Then show me the full config. " +
    `Save it with Dusk MCP (select_project "${slug}", then create_background_agent) only after I agree.`
  );
}

/**
 * Asks an agent to set up a whole project in Dusk, on one line for the same reason. The steps come
 * from dusk_guide. What the agent may do has to be said here, because it is the user who allows it.
 */
export function setupPrompt(slug: string, projectName: string): string {
  return (
    `Set up Dusk for project "${projectName}". ` +
    `Call select_project("${slug}"), then dusk_guide(topic="setup") over Dusk MCP, and follow it to the end. ` +
    "You have my go-ahead to create vault pages, drawings, _meta/runtime.yaml and the shared env files, " +
    "to use subagents, to install missing packages, and to start the services once. " +
    "Do not change tracked files or commit in the source repositories. " +
    "Ask me before you move an existing .env file, stop a process, or need a secret."
  );
}

/** Asks an agent to bring the docs back in line with the code. */
export function closeDriftPrompt(slug: string): string {
  return `Run refresh_queue() for project "${slug}" via Dusk MCP, inspect the tracked branch changes, update drifted pages and last_validated_commit, and verify audit() is clean.`;
}
