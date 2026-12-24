/**
 * Centralized Neovim + tmux inspired keybinding engine for Dusk.
 *
 * Design rules:
 * - Outside inputs & terminal:
 *   - `<Space>` is the Neovim leader (`<Space>ff`, `<Space>gs`, `<Space>aa`, etc.)
 *   - `Ctrl+b` is the tmux prefix (`Ctrl+b c/n/p/1..9/z/x/w`)
 *   - `Ctrl+h/l` and `Alt+h/l` switch active pane focus
 *   - `j/k/J/K/gg/G/Ctrl+d/Ctrl+u/h/l/Enter/H/]c/[c///?` drive navigation
 * - Inside `.xterm` (Agent Terminal):
 *   - Only `Alt+h/l` (pane focus), `Alt+1..9` and `Alt+[/]` (tabs), `Alt+-/=` (panel width),
 *     `Alt+z` (zoom), `Alt+n` (new tab), `Alt+i` (prompt box), and `Cmd/Ctrl+J` (toggle drawer)
 *     are intercepted.
 *   - `Ctrl+b`, `Esc`, `Ctrl+l`, `Space`, and all normal keys pass straight to the CLI.
 */

export type ActivePane = "sidebar" | "main" | "terminal";

export interface WhichKeyHint {
  key: string;
  label: string;
  group?: boolean;
}

export interface KeybindingDocSection {
  title: string;
  items: Array<{ keys: string; desc: string }>;
}

export const KEYBINDING_DOCS: KeybindingDocSection[] = [
  {
    title: "Pane Focus (Sidebar ↔ Main ↔ Terminal)",
    items: [
      { keys: "Alt+h / Alt+l", desc: "Move focus left / right (works inside Terminal too)" },
      { keys: "Ctrl+h / Ctrl+l", desc: "Move focus left / right (outside Terminal)" },
      { keys: "Alt+- / Alt+=", desc: "Narrow / widen the side panel if focused, else Agent Terminal" },
      { keys: "Space e", desc: "Focus the side panel" },
      { keys: "Space b  or  Cmd+\\", desc: "Collapse / expand the side panel" },
      { keys: "Space t  or  Cmd+J", desc: "Toggle & focus Agent Terminal" },
    ],
  },
  {
    title: "Navigation & Scrolling",
    items: [
      { keys: "j / k", desc: "Scroll down / up, or move selection in Explorer" },
      { keys: "J / K", desc: "Fast 5× scroll / jump down / up" },
      { keys: "Ctrl+d / Ctrl+u", desc: "Half-page scroll down / up" },
      { keys: "g g  /  G", desc: "Jump to top / bottom" },
      { keys: "Enter / l / h", desc: "Open file, expand folder, or collapse folder" },
      { keys: "H  or  Backspace", desc: "Go back to previous doc page" },
      { keys: "L", desc: "Go forward to the next doc page" },
      { keys: "] c  /  [ c", desc: "Next / previous diff hunk in Code Diff view" },
      { keys: "/", desc: "Focus search / filter input" },
    ],
  },
  {
    title: "Leader Chords (Space + …)",
    items: [
      { keys: "Space f f", desc: "Fuzzy file finder (Docs pages or Repo files)" },
      { keys: "Space f g", desc: "Search vault content (live grep)" },
      { keys: "Space f p", desc: "Copy current file / page path" },
      { keys: "Space d / c / r / x", desc: "Switch to Docs, Code, Runtime, or Diagrams" },
      { keys: "Space g s", desc: "Open Source Code → Changes (CodeMirror only)" },
      { keys: "Space g w", desc: "Switch Git Worktree / Branch" },
      { keys: "Space g r", desc: "Switch Source Repository" },
      { keys: "Space g d", desc: "Toggle Split/Inline diff (Code), or Diagrams (Docs)" },
      { keys: "Space a a", desc: "Send current file path to Agent Terminal" },
      { keys: "Space a b", desc: "Insert Bootstrap docs prompt in Agent Terminal" },
      { keys: "Space a d", desc: "Insert Audit & close drift prompt in Agent Terminal" },
      { keys: "Space a n", desc: "Insert Design an agent prompt in Agent Terminal" },
      { keys: "Space v a / g / d / s / r", desc: "Open Audit, Git/Sync, Dashboard, Sources, or Runtime" },
      { keys: "Space p", desc: "Switch Project" },
      { keys: "Space ,", desc: "Open Dusk Settings" },
    ],
  },
  {
    title: "Inside VS Code (every other key goes to VS Code)",
    items: [
      { keys: "Cmd+J  or  Ctrl+J", desc: "Toggle & focus Agent Terminal" },
      { keys: "Alt+l", desc: "Move focus to the Agent Terminal" },
    ],
  },
  {
    title: "Terminal Control (Ctrl+b prefix outside Terminal, Alt+ inside)",
    items: [
      { keys: "Ctrl+b c  or  Alt+n", desc: "Open new Agent Terminal launcher" },
      { keys: "Ctrl+b n / p  or  Alt+] / Alt+[", desc: "Next / previous Agent Terminal tab" },
      { keys: "Ctrl+b 1..9  or  Alt+1..9", desc: "Jump directly to Terminal tab 1..9" },
      { keys: "Ctrl+b z  or  Alt+z", desc: "Zoom / restore Agent Terminal width" },
      { keys: "Ctrl+b x", desc: "Close active Agent Terminal tab" },
      { keys: "Alt+i", desc: "Switch between the prompt box and the agent's own input" },
      { keys: "Ctrl+b w", desc: "Quick Project switcher (choose-tree)" },
      { keys: "?", desc: "Toggle this Keybindings help modal" },
    ],
  },
];

export const WHICH_KEY_MENUS: Record<string, { title: string; hints: WhichKeyHint[] }> = {
  Space: {
    title: "<Space> Leader",
    hints: [
      { key: "f", label: "+find / file", group: true },
      { key: "g", label: "+git / code", group: true },
      { key: "a", label: "+agent", group: true },
      { key: "v", label: "+vault views", group: true },
      { key: "d", label: "Docs view" },
      { key: "c", label: "Code view" },
      { key: "r", label: "Runtime view" },
      { key: "x", label: "Diagrams view" },
      { key: "e", label: "Focus Explorer" },
      { key: "b", label: "Toggle Sidebar" },
      { key: "t", label: "Toggle Terminal" },
      { key: "p", label: "Projects" },
      { key: ",", label: "Settings" },
    ],
  },
  "Space f": {
    title: "<Space> f · Find & File",
    hints: [
      { key: "f", label: "Find files" },
      { key: "g", label: "Vault grep" },
      { key: "p", label: "Copy file path" },
    ],
  },
  "Space g": {
    title: "<Space> g · Git & Code",
    hints: [
      { key: "s", label: "Git status / Changes" },
      { key: "w", label: "Switch worktree" },
      { key: "r", label: "Switch repo" },
      { key: "d", label: "Split/Inline diff · Diagrams" },
    ],
  },
  "Space a": {
    title: "<Space> a · Agent",
    hints: [
      { key: "a", label: "Send active path to agent" },
      { key: "b", label: "Bootstrap docs prompt" },
      { key: "d", label: "Audit & close drift prompt" },
      { key: "n", label: "Design an agent prompt" },
    ],
  },
  "Space v": {
    title: "<Space> v · Vault Views",
    hints: [
      { key: "a", label: "Audit & Drift" },
      { key: "g", label: "Git / Sync" },
      { key: "d", label: "Dashboard" },
      { key: "s", label: "Sources" },
      { key: "r", label: "Local Runtime" },
    ],
  },
  "Ctrl+b": {
    title: "Ctrl+b · tmux Prefix",
    hints: [
      { key: "c", label: "New terminal" },
      { key: "n", label: "Next tab" },
      { key: "p", label: "Prev tab" },
      { key: "1-9", label: "Tab index" },
      { key: "z", label: "Zoom terminal" },
      { key: "x", label: "Close tab" },
      { key: "w", label: "Switch project" },
      { key: "h/l", label: "Focus pane" },
    ],
  },
  g: {
    title: "g · Goto",
    hints: [{ key: "g", label: "Top of view" }],
  },
  "]": {
    title: "] · Next",
    hints: [{ key: "c", label: "Next diff change" }],
  },
  "[": {
    title: "[ · Previous",
    hints: [{ key: "c", label: "Previous diff change" }],
  },
};

export type DuskCommand =
  | { type: "pane:move"; dir: "left" | "right" }
  | { type: "pane:focus"; pane: ActivePane }
  | { type: "pane:resize"; delta: number }
  | { type: "sidebar:toggle" }
  | { type: "mode:docs" }
  | { type: "mode:code"; tab?: "changes" | "files" }
  | { type: "mode:runtime" }
  | { type: "mode:diagrams" }
  | { type: "nav:back" }
  | { type: "nav:forward" }
  | { type: "nav:settings" }
  | { type: "nav:vault"; view: "audit" | "git" | "dashboard" | "sources" | "diagrams" | "runtime" }
  | { type: "nav:search" }
  | { type: "palette:open"; kind: "files" | "projects" | "worktrees" | "repos" }
  | { type: "help:toggle" }
  | { type: "copy:path" }
  | { type: "code:toggle-diff-layout" }
  | { type: "code:diff-nav"; dir: "next" | "prev" }
  | { type: "code:select-worktree"; repo: string; worktree: string }
  | { type: "code:select-repo"; repo: string }
  | { type: "scroll:lines"; delta: number }
  | { type: "scroll:half-page"; dir: "down" | "up" }
  | { type: "scroll:edge"; edge: "top" | "bottom" }
  | { type: "tree:move"; delta: number }
  | { type: "tree:open" }
  | { type: "tree:collapse" }
  | { type: "terminal:toggle" }
  | { type: "terminal:new" }
  | { type: "terminal:cycle"; delta: 1 | -1 }
  | { type: "terminal:index"; index: number }
  | { type: "terminal:zoom" }
  | { type: "terminal:resize"; delta: number }
  | { type: "terminal:close-active" }
  | { type: "terminal:send"; text: string; toast?: string }
  | { type: "terminal:focus" }
  | { type: "terminal:toggle-input" };

type Listener = (cmd: DuskCommand) => void;
const listeners = new Set<Listener>();

export function dispatchDuskCommand(cmd: DuskCommand): void {
  for (const fn of Array.from(listeners)) {
    fn(cmd);
  }
}

export function subscribeDuskCommands(fn: Listener): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

/** Check whether keyboard focus is inside an editable form field (excluding xterm/codemirror). */
export function isEditableElement(el: Element | null): boolean {
  if (!el) return false;
  if (el.closest(".xterm")) return false;
  if (el.closest(".cm-editor")) {
    // Allow CodeMirror's Search panel inputs to type normally, while read-only editor content stays navigable
    return Boolean(el.closest(".cm-panels"));
  }
  const tag = el.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  if ((el as HTMLElement).isContentEditable) return true;
  return false;
}

export function isInsideTerminal(el: Element | null): boolean {
  return Boolean(el?.closest(".xterm"));
}

/** The agent prompt box, where Alt+[ and Alt+] switch tabs instead of typing a symbol. */
export function isInsidePromptBox(el: Element | null): boolean {
  return Boolean(el?.closest("[data-prompt-box]"));
}

/** The only keys Dusk takes while the keyboard is in VS Code. */
export function matchVSCodeKey(e: KeyboardEvent): DuskCommand | null {
  if (e.shiftKey) return null;
  if ((e.metaKey || e.ctrlKey) && !e.altKey && e.code === "KeyJ") return { type: "terminal:toggle" };
  if (e.altKey && !e.metaKey && !e.ctrlKey && e.code === "KeyL") {
    return { type: "pane:move", dir: "right" };
  }
  return null;
}

/** Pixels one Alt+- or Alt+= press adds to or takes from a panel. */
const PANE_RESIZE_STEP = 40;

/**
 * Shared check for terminal-safe Alt shortcuts (uses physical `e.code` so macOS Option symbols
 * like `˙` or `¬` never interfere).
 */
export function matchTerminalEscapeKey(e: KeyboardEvent): DuskCommand | null {
  if (!e.altKey || e.ctrlKey || e.metaKey) return null;
  if (e.code === "KeyH") return { type: "pane:move", dir: "left" };
  if (e.code === "KeyL") return { type: "pane:move", dir: "right" };
  if (e.code === "KeyZ") return { type: "terminal:zoom" };
  if (e.code === "KeyN") return { type: "terminal:new" };
  if (e.code === "KeyI") return { type: "terminal:toggle-input" };
  if (e.code.startsWith("Digit")) {
    const num = Number(e.code.slice(5));
    if (num >= 1 && num <= 9) return { type: "terminal:index", index: num - 1 };
  }
  if (e.shiftKey) return null;
  if (e.code === "BracketRight") return { type: "terminal:cycle", delta: 1 };
  if (e.code === "BracketLeft") return { type: "terminal:cycle", delta: -1 };
  if (e.code === "Equal") return { type: "pane:resize", delta: PANE_RESIZE_STEP };
  if (e.code === "Minus") return { type: "pane:resize", delta: -PANE_RESIZE_STEP };
  return null;
}
