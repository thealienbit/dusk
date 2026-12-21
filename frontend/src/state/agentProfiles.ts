interface QuickKey {
  label: string;
  data: string;
  title: string;
}

/** What Dusk's prompt box needs to know about an agent. */
export interface AgentProfile {
  name: string;
  /** Characters that open something in the agent when typed first, such as its command menu. */
  handoffChars: string;
  /** Buttons for answering the agent without leaving the box. */
  quickKeys: QuickKey[];
}

const ESC: QuickKey = { label: "Esc", data: "\x1b", title: "Send Esc: interrupt or go back" };
const NUMBERS: QuickKey[] = ["1", "2", "3"].map((digit) => ({
  label: digit,
  data: digit,
  title: `Choose option ${digit}`,
}));

const PROFILES: Record<string, AgentProfile> = {
  claude: { name: "Claude", handoffChars: "/?!", quickKeys: [...NUMBERS, ESC] },
  codex: { name: "Codex", handoffChars: "/?!", quickKeys: [...NUMBERS, ESC] },
  agy: { name: "Antigravity", handoffChars: "/?!", quickKeys: [ESC] },
  // "?" is ordinary text in OpenCode
  opencode: { name: "OpenCode", handoffChars: "/!", quickKeys: [ESC] },
  cursor: { name: "Cursor", handoffChars: "/?!", quickKeys: [ESC] },
};

/** Programs that need every key as it is typed, for completion, history or Vim commands. */
const DIRECT_INPUT = new Set(["shell", "neovim"]);

/**
 * The prompt box profile for a terminal, or null if it has no box. An agent Dusk has no profile
 * for gets a basic one: "/" opens commands in nearly every agent, and Alt+I reaches the rest.
 */
export function agentProfile(preset: string, label: string): AgentProfile | null {
  if (DIRECT_INPUT.has(preset)) return null;
  return PROFILES[preset] ?? { name: label, handoffChars: "/", quickKeys: [ESC] };
}
