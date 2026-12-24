import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { NavLink, useLocation } from "react-router-dom";
import {
  Bot,
  ChevronDown,
  FolderGit2,
  GitBranch,
  LayoutDashboard,
  Layers,
  Plug,
  Server,
  ShieldCheck,
} from "lucide-react";
import { dispatchDuskCommand } from "../../keybindings";

/** Pages shared by every mode. */
export const PROJECT_PAGES = [
  { path: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { path: "sources", label: "Sources", icon: FolderGit2 },
  { path: "git", label: "Git / Sync", icon: GitBranch },
  { path: "mcp", label: "MCP servers", icon: Plug },
  { path: "audit", label: "Audit & Drift", icon: ShieldCheck },
  { path: "agents", label: "Autonomous agents", icon: Bot },
] as const;

const itemClass =
  "flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px] transition focus:outline-none focus-visible:ring-1 focus-visible:ring-[#ff9e64]";
const idleItem =
  "text-neutral-600 hover:bg-neutral-100 hover:text-neutral-950 dark:text-neutral-300 dark:hover:bg-neutral-800/70 dark:hover:text-neutral-50";
const currentItem =
  "bg-neutral-200/80 font-medium text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50";
const itemHint = "font-mono text-[11px] font-normal text-neutral-400";
const divider = "my-1 border-t border-neutral-200/80 dark:border-neutral-800";

interface ProjectMenuProps {
  slug: string;
  projectName: string;
  sourceCount: number;
}

/** The project's name in the top bar. Opens Runtime, the shared pages and the project switcher. */
export function ProjectMenu({ slug, projectName, sourceCount }: ProjectMenuProps) {
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);

  const base = `/projects/${encodeURIComponent(slug)}`;

  useEffect(() => setOpen(false), [pathname]);

  useEffect(() => {
    if (!open) return;
    rootRef.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus();
    const onPointerDown = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("pointerdown", onPointerDown);
    return () => window.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === "Enter") {
      // Activate the focused item instead of the side panel's selected row.
      // Space is left alone: it is Dusk's leader key everywhere.
      e.stopPropagation();
      return;
    }
    if (!open) return;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
      triggerRef.current?.focus();
      return;
    }
    const step = e.key === "ArrowDown" || e.key === "j" ? 1 : e.key === "ArrowUp" || e.key === "k" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    e.stopPropagation();
    const items = Array.from(
      rootRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') || []
    );
    const index = items.indexOf(document.activeElement as HTMLElement);
    items[(index + step + items.length) % items.length]?.focus();
  };

  return (
    <div ref={rootRef} onKeyDown={onKeyDown} className="relative min-w-0 shrink-0">
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        title="Runtime, Dashboard, Sources and other project pages"
        className={`flex h-7 items-center gap-1 rounded-md px-1.5 text-xs font-semibold text-neutral-950 transition dark:text-neutral-50 ${
          open
            ? "bg-neutral-200/80 dark:bg-neutral-800"
            : "hover:bg-neutral-200/60 dark:hover:bg-neutral-800"
        }`}
      >
        <span className="max-w-[180px] truncate">{projectName}</span>
        <ChevronDown className="h-3 w-3 shrink-0 text-neutral-400" />
      </button>

      {open && (
        <div
          role="menu"
          aria-label="Project"
          className="absolute top-full left-0 z-40 mt-1 w-56 rounded-lg border border-neutral-200 bg-white p-1 shadow-lg dark:border-neutral-800 dark:bg-neutral-900"
        >
          <NavLink
            to={`${base}/runtime`}
            role="menuitem"
            onClick={() => setOpen(false)}
            className={({ isActive }) => `${itemClass} ${isActive ? currentItem : idleItem}`}
          >
            <Server className="h-3.5 w-3.5 shrink-0" />
            <span className="flex-1">Runtime</span>
            <span className={itemHint}>Space r</span>
          </NavLink>
          <div className={divider} />
          {PROJECT_PAGES.map(({ path, label, icon: Icon }) => (
            <NavLink
              key={path}
              to={`${base}/${path}`}
              role="menuitem"
              onClick={() => setOpen(false)}
              className={({ isActive }) => `${itemClass} ${isActive ? currentItem : idleItem}`}
            >
              <Icon className="h-3.5 w-3.5 shrink-0" />
              <span className="flex-1">{label}</span>
              {path === "sources" && <span className={itemHint}>{sourceCount}</span>}
            </NavLink>
          ))}
          <div className={divider} />
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              dispatchDuskCommand({ type: "palette:open", kind: "projects" });
            }}
            className={`${itemClass} ${idleItem}`}
          >
            <Layers className="h-3.5 w-3.5 shrink-0" />
            <span className="flex-1">Switch project…</span>
            <span className={itemHint}>Space p</span>
          </button>
        </div>
      )}
    </div>
  );
}
