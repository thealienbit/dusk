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
