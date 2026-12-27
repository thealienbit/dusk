import type { AgentProfile } from "./agentProfiles";

export interface PhoneKey {
  label: string;
  title: string;
  data: string;
  /** Set for arrow keys, whose code depends on what the program asked for. */
  arrow?: "A" | "B" | "C" | "D";
}

function key(label: string, title: string, data: string): PhoneKey {
  return { label, title, data };
}

function arrow(label: string, title: string, code: "A" | "B" | "C" | "D"): PhoneKey {
  return { label, title, data: `\x1b[${code}`, arrow: code };
}

const UP = arrow("↑", "Up", "A");
const DOWN = arrow("↓", "Down", "B");
const RIGHT = arrow("→", "Right", "C");
const LEFT = arrow("←", "Left", "D");
const ENTER = key("⏎", "Enter", "\r");
const TAB = key("Tab", "Tab", "\t");
const SHIFT_TAB = key("⇧Tab", "Shift+Tab", "\x1b[Z");
const CTRL_C = key("^C", "Ctrl+C", "\x03");

/** Keys a phone's keyboard lacks: one row that always shows, and more behind a button. */
export function phoneKeys(profile: AgentProfile | null): { main: PhoneKey[]; more: PhoneKey[] } {
  if (profile) {
    return {
      main: [...profile.quickKeys, UP, DOWN, ENTER],
      more: [SHIFT_TAB, TAB, LEFT, RIGHT, key("Space", "Space", " "), CTRL_C],
    };
  }
  return {
    main: [key("Esc", "Esc", "\x1b"), TAB, CTRL_C, UP, DOWN, ENTER],
    more: [
      LEFT,
      RIGHT,
      SHIFT_TAB,
      key("^D", "Ctrl+D", "\x04"),
      key("^R", "Ctrl+R", "\x12"),
      key("/", "Slash", "/"),
      key("|", "Pipe", "|"),
      key("~", "Tilde", "~"),
    ],
  };
}

/** What a key sends. Programs can ask for a second set of arrow key codes. */
export function phoneKeyData({ data, arrow: code }: PhoneKey, applicationCursorKeys: boolean): string {
  return code && applicationCursorKeys ? `\x1bO${code}` : data;
}
