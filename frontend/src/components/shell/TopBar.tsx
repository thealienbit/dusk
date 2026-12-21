import { createContext, useContext, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import {
  Keyboard,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  Sun,
  Terminal,
} from "lucide-react";
import { dispatchDuskCommand } from "../../keybindings";
import { useTheme } from "../../theme";

export interface TopBarSlots {
  location: HTMLElement | null;
  actions: HTMLElement | null;
}

export const TopBarSlotsContext = createContext<TopBarSlots>({ location: null, actions: null });

/** Renders a page's current location (file path, log name) into the shared top bar. */
export function TopBarLocation({ children }: { children: ReactNode }) {
  const { location } = useContext(TopBarSlotsContext);
  return location ? createPortal(children, location) : null;
}

/** Renders a page's own actions (File/Diff, log filter, Save) into the shared top bar. */
export function TopBarActions({ children }: { children: ReactNode }) {
  const { actions } = useContext(TopBarSlotsContext);
  return actions ? createPortal(children, actions) : null;
}

const iconButton =
  "inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100";

interface TopBarProps {
  projectName: string;
  /** Location for pages that don't render their own. */
  location: ReactNode;
  sidebarCollapsed: boolean;
  terminalOpen: boolean;
  runningTerminals: number;
  onLocationSlot: (el: HTMLElement | null) => void;
  onActionsSlot: (el: HTMLElement | null) => void;
}

/** The one top bar shared by every project page. */
export function TopBar({
  projectName,
  location,
  sidebarCollapsed,
  terminalOpen,
  runningTerminals,
  onLocationSlot,
  onActionsSlot,
}: TopBarProps) {
  const { theme, toggle } = useTheme();
  const sidebarLabel = sidebarCollapsed ? "Expand side panel" : "Collapse side panel";

  return (
    <header className="flex h-11 shrink-0 items-center gap-3 border-b border-neutral-200 bg-neutral-50/70 px-2.5 dark:border-neutral-800/80 dark:bg-neutral-950">
      <div className="flex min-w-0 flex-1 items-center gap-1.5">
        <button
          type="button"
          onClick={() => dispatchDuskCommand({ type: "sidebar:toggle" })}
          title={`${sidebarLabel} (Cmd+\\ or Space b)`}
          aria-label={sidebarLabel}
          className={iconButton}
        >
          {sidebarCollapsed ? (
            <PanelLeftOpen className="h-4 w-4" />
          ) : (
            <PanelLeftClose className="h-4 w-4" />
          )}
        </button>
        <Link
          to="/"
          title="All projects"
          className="shrink-0 rounded-md px-1.5 py-1 text-xs text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
        >
          Projects
        </Link>
        <span className="text-xs text-neutral-300 dark:text-neutral-700">/</span>
        <span className="max-w-[200px] shrink-0 truncate px-1 text-xs font-semibold text-neutral-950 dark:text-neutral-50">
          {projectName}
        </span>
        <span className="text-xs text-neutral-300 dark:text-neutral-700">/</span>
        <div className="flex min-w-0 flex-1 items-center gap-2 px-1">
          {location}
          <div ref={onLocationSlot} className="flex min-w-0 items-center gap-2 empty:hidden" />
        </div>
      </div>

      <div ref={onActionsSlot} className="flex shrink-0 items-center gap-2 empty:hidden" />

      <div className="flex shrink-0 items-center gap-1 border-l border-neutral-200 pl-2.5 dark:border-neutral-800">
        <button
          type="button"
          onClick={() => dispatchDuskCommand({ type: "terminal:toggle" })}
          title="Toggle Agent Terminal (Cmd/Ctrl+J or Space t)"
          aria-label="Toggle Agent Terminal"
          aria-pressed={terminalOpen}
          className={`inline-flex h-7 items-center gap-1.5 rounded-md px-2 text-xs font-medium transition ${
            terminalOpen
              ? "bg-neutral-900 text-white dark:bg-neutral-100 dark:text-neutral-950"
              : "text-neutral-600 hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-300 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
          }`}
        >
          <Terminal className="h-3.5 w-3.5" />
          <span>Agent</span>
          {runningTerminals > 0 && <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />}
        </button>
        <button
          type="button"
          onClick={() => dispatchDuskCommand({ type: "help:toggle" })}
          title="Keyboard shortcuts (?)"
          aria-label="Keyboard shortcuts"
          className={iconButton}
        >
          <Keyboard className="h-3.5 w-3.5" />
        </button>
        <Link
          to="/settings"
          title="Settings (Space ,)"
          aria-label="Settings"
          className={iconButton}
        >
          <Settings className="h-3.5 w-3.5" />
        </Link>
        <button
          type="button"
          onClick={toggle}
          title="Toggle theme"
          aria-label="Toggle theme"
          className={iconButton}
        >
          {theme === "light" ? <Moon className="h-3.5 w-3.5" /> : <Sun className="h-3.5 w-3.5" />}
        </button>
      </div>
    </header>
  );
}
