/** What Dusk's prompt box needs to know about an agent. Agents without one have no box. */
export interface AgentProfile {
  name: string;
  /** Characters that open something in the agent when typed first, such as its command menu. */
  handoffChars: string;
  /** Buttons for answering the agent without leaving the box. */
  quickKeys: Array<{ label: string; data: string; title: string }>;
}

const PROFILES: Record<string, AgentProfile> = {
  claude: {
    name: "Claude",
    handoffChars: "/?!",
    quickKeys: [
      { label: "1", data: "1", title: "Choose option 1" },
      { label: "2", data: "2", title: "Choose option 2" },
      { label: "3", data: "3", title: "Choose option 3" },
      { label: "Esc", data: "\x1b", title: "Send Esc: interrupt or go back" },
    ],
  },
};

export function agentProfile(preset: string): AgentProfile | null {
  return PROFILES[preset] ?? null;
}
