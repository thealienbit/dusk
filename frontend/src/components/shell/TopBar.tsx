import { createContext, useContext, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import {
  Keyboard,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
  Sun,
  Terminal,
} from "lucide-react";
import { dispatchDuskCommand } from "../../keybindings";
import { useTheme } from "../../theme";
import { ModeSwitch, type ProjectMode } from "./ModeSwitch";
import { ProjectMenu } from "./ProjectMenu";

export interface TopBarSlots {
  location: HTMLElement | null;
  actions: HTMLElement | null;
  /** The right end of the header on a phone, which has no top bar. */
  phoneHeader: HTMLElement | null;
  /** The bar above the tabs on a phone. */
  phoneFooter: HTMLElement | null;
}

export const TopBarSlotsContext = createContext<TopBarSlots>({
  location: null,
  actions: null,
  phoneHeader: null,
  phoneFooter: null,
});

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

/** Renders a page's or list's own buttons into the header of a phone screen. */
export function PhoneHeaderActions({ children }: { children: ReactNode }) {
  const { phoneHeader } = useContext(TopBarSlotsContext);
  return phoneHeader ? createPortal(children, phoneHeader) : null;
}

/** Renders a page's main buttons into the bar above a phone's tabs, where they stay in reach. */
export function PhoneFooterActions({ children }: { children: ReactNode }) {
  const { phoneFooter } = useContext(TopBarSlotsContext);
  return phoneFooter ? createPortal(children, phoneFooter) : null;
}

const iconButton =
  "inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100";

interface TopBarProps {
  slug: string;
  projectName: string;
  sourceCount: number;
  mode: ProjectMode;
  modeHrefs: Record<ProjectMode, string>;
  /** Location for pages that don't render their own. */
  location: ReactNode;
  /** False when the view has no side panel. Its button then stays, disabled, so the bar never shifts. */
  hasSidebar: boolean;
  sidebarCollapsed: boolean;
  /** Offers the file finder, for the Code view without its side panel. */
  showFindFile: boolean;
  terminalOpen: boolean;
  runningTerminals: number;
  onLocationSlot: (el: HTMLElement | null) => void;
  onActionsSlot: (el: HTMLElement | null) => void;
}

/** The one top bar shared by every project page. */
export function TopBar({
  slug,
  projectName,
  sourceCount,
  mode,
  modeHrefs,
  location,
  hasSidebar,
  sidebarCollapsed,
  showFindFile,
  terminalOpen,
  runningTerminals,
  onLocationSlot,
  onActionsSlot,
}: TopBarProps) {
  const { theme, toggle } = useTheme();
  const sidebarLabel = !hasSidebar
    ? "No side panel with this editor"
    : sidebarCollapsed
      ? "Expand side panel"
      : "Collapse side panel";

  return (
    <header className="flex h-11 shrink-0 items-center gap-3 border-b border-neutral-200 bg-neutral-50/70 px-2.5 dark:border-neutral-800/80 dark:bg-neutral-950">
      <div className="flex min-w-0 flex-1 items-center gap-1.5">
        <button
          type="button"
          onClick={() => dispatchDuskCommand({ type: "sidebar:toggle" })}
          disabled={!hasSidebar}
          title={hasSidebar ? `${sidebarLabel} (Cmd+\\ or Space b)` : sidebarLabel}
          aria-label={sidebarLabel}
          className={`${iconButton} disabled:pointer-events-none disabled:opacity-35`}
        >
          {sidebarCollapsed || !hasSidebar ? (
            <PanelLeftOpen className="h-4 w-4" />
          ) : (
            <PanelLeftClose className="h-4 w-4" />
          )}
        </button>
        <Link
          to="/"
          title="All projects"
          className="hidden shrink-0 rounded-md px-1.5 py-1 text-xs text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100 md:block"
        >
          Projects
        </Link>
        <span className="hidden text-xs text-neutral-300 md:inline dark:text-neutral-700">/</span>
        <ProjectMenu slug={slug} projectName={projectName} sourceCount={sourceCount} />
        <ModeSwitch mode={mode} hrefs={modeHrefs} />
        <div className="flex min-w-0 flex-1 items-center gap-2 overflow-hidden px-1">
          {location}
          <div ref={onLocationSlot} className="flex min-w-0 items-center gap-2 empty:hidden" />
        </div>
      </div>

      <div ref={onActionsSlot} className="flex shrink-0 items-center gap-2 empty:hidden" />

      {showFindFile && (
        <button
          type="button"
          // Keeps the keyboard in the editor, which gets it back when the finder closes
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => dispatchDuskCommand({ type: "palette:open", kind: "files" })}
          title="Find file (Space f f)"
          aria-label="Find file"
          className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-md border border-neutral-200 bg-white px-2 text-xs text-neutral-500 transition hover:border-neutral-300 hover:text-neutral-900 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-400 dark:hover:border-neutral-700 dark:hover:text-neutral-100"
        >
          <Search className="h-3.5 w-3.5" />
          <span className="hidden lg:inline">Find file</span>
        </button>
      )}

      <div className="flex shrink-0 items-center gap-1 border-l border-neutral-200 pl-2.5 dark:border-neutral-800">
        <button
          type="button"
          onClick={() => dispatchDuskCommand({ type: "terminal:toggle" })}
          title="Toggle Agent Terminal (Cmd/Ctrl+J or Space t)"
          aria-label="Toggle Agent Terminal"
          aria-pressed={terminalOpen}
          className={`inline-flex h-7 items-center gap-1.5 rounded-md px-2 text-xs font-medium transition ${
            terminalOpen
              ? "bg-neutral-900 text-white dark:bg-solid dark:text-neutral-950"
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
