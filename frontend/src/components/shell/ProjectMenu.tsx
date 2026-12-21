import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { NavLink, useLocation } from "react-router-dom";
import {
  ChevronUp,
  FolderGit2,
  GitBranch,
  LayoutDashboard,
  LayoutGrid,
  PenTool,
  ShieldCheck,
} from "lucide-react";

/** Pages shared by Docs, Code and Runtime. */
export const PROJECT_PAGES = [
  { path: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { path: "sources", label: "Sources", icon: FolderGit2 },
  { path: "git", label: "Git / Sync", icon: GitBranch },
  { path: "audit", label: "Audit & Drift", icon: ShieldCheck },
  { path: "diagrams", label: "Diagrams", icon: PenTool },
] as const;

interface ProjectMenuProps {
  slug: string;
  sourceCount: number;
  collapsed: boolean;
}

/** Bottom row of the side panel. Always collapsed; opens the shared pages as a popup menu. */
export function ProjectMenu({ slug, sourceCount, collapsed }: ProjectMenuProps) {
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);

  const base = `/projects/${encodeURIComponent(slug)}`;
  const current = PROJECT_PAGES.find((page) => pathname === `${base}/${page.path}`);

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
    <div
      ref={rootRef}
      onKeyDown={onKeyDown}
      className="relative shrink-0 border-t border-neutral-200/80 p-1.5 dark:border-neutral-800/80"
    >
      {open && (
        <div
          role="menu"
          aria-label="Project pages"
          className={`absolute z-30 rounded-lg border border-neutral-200 bg-white p-1 shadow-lg dark:border-neutral-800 dark:bg-neutral-900 ${
            collapsed ? "bottom-1.5 left-full ml-1.5 w-52" : "inset-x-1.5 bottom-full mb-1"
          }`}
        >
          {PROJECT_PAGES.map(({ path, label, icon: Icon }) => (
            <NavLink
              key={path}
              to={`${base}/${path}`}
              role="menuitem"
              onClick={() => setOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-md px-2 py-1.5 text-[13px] transition focus:outline-none focus-visible:ring-1 focus-visible:ring-[#ff9e64] ${
                  isActive
                    ? "bg-neutral-200/80 font-medium text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
                    : "text-neutral-600 hover:bg-neutral-100 hover:text-neutral-950 dark:text-neutral-300 dark:hover:bg-neutral-800/70 dark:hover:text-neutral-50"
                }`
              }
            >
              <Icon className="h-3.5 w-3.5 shrink-0" />
              <span className="flex-1">{label}</span>
              {path === "sources" && (
                <span className="font-mono text-[11px] text-neutral-400">{sourceCount}</span>
              )}
            </NavLink>
          ))}
        </div>
      )}

      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Project pages"
        title="Dashboard, Sources, Git / Sync, Audit & Drift, Diagrams"
        className={`flex h-8 items-center rounded-md text-[13px] transition ${
          collapsed ? "w-full justify-center" : "w-full gap-2 px-2"
        } ${
          open || current
            ? "bg-neutral-200/70 text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
            : "text-neutral-600 hover:bg-neutral-200/50 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800/60 dark:hover:text-neutral-100"
        }`}
      >
        <LayoutGrid className="h-3.5 w-3.5 shrink-0" />
        {!collapsed && (
          <>
            <span className="font-medium">Project</span>
            {current && (
              <span className="min-w-0 truncate text-xs text-neutral-500 dark:text-neutral-400">
                {current.label}
              </span>
            )}
            <ChevronUp
              className={`ml-auto h-3.5 w-3.5 shrink-0 text-neutral-400 transition-transform ${
                open ? "rotate-180" : ""
              }`}
            />
          </>
        )}
      </button>
    </div>
  );
}
