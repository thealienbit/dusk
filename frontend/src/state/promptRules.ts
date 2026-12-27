export interface PromptKey {
  key: string;
  shiftKey: boolean;
  ctrlKey: boolean;
  altKey: boolean;
  metaKey: boolean;
  isComposing: boolean;
}

export interface PromptContext {
  text: string;
  handoffChars: string;
  /** False on phones, where Enter adds a line and only the Send button sends. */
  enterSends: boolean;
  /** Whether the agent's program asked for application cursor keys. */
  applicationCursorKeys: boolean;
}

export type PromptAction =
  /** Let the textbox handle the key. */
  | { type: "edit" }
  /** Swallow the key. */
  | { type: "ignore" }
  | { type: "submit" }
  /** Send keys to the agent and stay in the box. */
  | { type: "send"; data: string }
  /** Send keys to the agent and move there. */
  | { type: "handoff"; data: string };

const EDIT: PromptAction = { type: "edit" };

/** Decide what a key pressed in the prompt box does. */
export function promptKeyAction(key: PromptKey, context: PromptContext): PromptAction {
  // Enter and arrows belong to the input method while it is composing a character
  if (key.isComposing) return EDIT;

  const empty = context.text === "";
  const ctrlOnly = key.ctrlKey && !key.altKey && !key.metaKey && !key.shiftKey;
  if (key.key === "Escape" || (ctrlOnly && key.key === "[")) return { type: "send", data: "\x1b" };
  if (ctrlOnly && key.key === "c" && empty) return { type: "send", data: "\x03" };
  if (key.ctrlKey || key.metaKey) return EDIT;

  if (key.key === "Tab") {
    if (key.shiftKey) return { type: "send", data: "\x1b[Z" };
    return empty ? { type: "handoff", data: "\t" } : { type: "ignore" };
  }
  if (key.key === "Enter" && !key.shiftKey && !key.altKey) {
    if (!context.enterSends) return EDIT;
    // Never pass an empty Enter on: it could approve a permission prompt by accident
    return context.text.trim() ? { type: "submit" } : { type: "ignore" };
  }
  if (!empty) return EDIT;

  if ((key.key === "ArrowUp" || key.key === "ArrowDown") && !key.shiftKey && !key.altKey) {
    const prefix = context.applicationCursorKeys ? "\x1bO" : "\x1b[";
    return { type: "handoff", data: prefix + (key.key === "ArrowUp" ? "A" : "B") };
  }
  if (key.key.length === 1 && context.handoffChars.includes(key.key)) {
    return { type: "handoff", data: key.key };
  }
  return EDIT;
}

/** Text to submit. A space typed to keep a command such as "/compact" in the box is dropped. */
export function promptToSubmit(text: string, handoffChars: string): string {
  const trimmed = text.trim();
  return handoffChars.includes(trimmed.charAt(0)) ? trimmed : text.trimEnd();
}

/** Add text to a draft, separated from what is already there. */
export function appendToDraft(draft: string, text: string): string {
  return draft && !/\s$/.test(draft) ? `${draft} ${text}` : draft + text;
}
