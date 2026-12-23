import { useEffect, useState, type FormEvent, type ReactNode, type RefObject } from "react";
import { Link } from "react-router-dom";
import { BookOpen, Code2, PenTool, Search, Server, X } from "lucide-react";
import { ProjectMenu } from "./ProjectMenu";

export type ProjectMode = "docs" | "code" | "runtime" | "diagrams";

const MODES = [
  { id: "docs", label: "Docs", icon: BookOpen, keys: "Space d" },
  { id: "code", label: "Code", icon: Code2, keys: "Space c" },
  { id: "runtime", label: "Runtime", icon: Server, keys: "Space r" },
  { id: "diagrams", label: "Diagrams", icon: PenTool, keys: "Space x" },
] as const;

export const SIDEBAR_DEFAULT_WIDTH = 280;
export const SIDEBAR_MIN_WIDTH = 240;
export const SIDEBAR_MAX_WIDTH = 520;

interface ProjectSidebarProps {
  slug: string;
  mode: ProjectMode;
  modeHrefs: Record<ProjectMode, string>;
  sourceCount: number;
  collapsed: boolean;
  width: number;
  onWidthChange: (width: number) => void;
  focused: boolean;
  onFocus: () => void;
  search: {
    value: string;
    placeholder: string;
    onChange: (value: string) => void;
    onSubmit: () => void;
  };
  searchInputRef: RefObject<HTMLInputElement | null>;
  children: ReactNode;
}

/**
 * The one side panel shared by Docs, Code, Runtime and Diagrams: mode switch and search on top,
 * the mode's own scrolling content in the middle, shared project pages at the bottom.
 */
export function ProjectSidebar({
  slug,
  mode,
  modeHrefs,
  sourceCount,
  collapsed,
  width,
  onWidthChange,
  focused,
  onFocus,
  search,
  searchInputRef,
  children,
}: ProjectSidebarProps) {
  const [resizing, setResizing] = useState(false);

  useEffect(() => {
    if (!resizing) return;
    const onMove = (e: MouseEvent) => {
      const max = Math.min(
        SIDEBAR_MAX_WIDTH,
        Math.max(SIDEBAR_MIN_WIDTH, window.innerWidth - 360)
      );
      onWidthChange(Math.min(max, Math.max(SIDEBAR_MIN_WIDTH, e.clientX)));
    };
    const onUp = () => setResizing(false);
    document.body.style.userSelect = "none";
    document.body.style.cursor = "col-resize";
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [resizing, onWidthChange]);

  if (collapsed) {
    return (
      <aside
        aria-label="Project side panel"
        className="flex w-12 shrink-0 flex-col justify-between border-r border-neutral-200 bg-neutral-50/70 dark:border-neutral-800/80 dark:bg-neutral-950"
      >
        <nav aria-label="Mode" className="flex flex-col items-center gap-1.5 py-2.5">
          {MODES.map(({ id, label, icon: Icon, keys }) => (
            <Link
              key={id}
              to={modeHrefs[id]}
              title={`${label} (${keys})`}
              aria-label={label}
              aria-current={mode === id ? "true" : undefined}
              className={`inline-flex h-8 w-8 items-center justify-center rounded-lg transition ${
                mode === id
                  ? "bg-neutral-900 text-white shadow-2xs dark:bg-solid dark:text-neutral-950"
                  : "text-neutral-500 hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
              }`}
            >
              <Icon className="h-4 w-4" />
            </Link>
          ))}
        </nav>
        <ProjectMenu slug={slug} sourceCount={sourceCount} collapsed />
      </aside>
    );
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    search.onSubmit();
  };

  return (
    <aside
      aria-label="Project side panel"
      style={{ width: `${width}px` }}
      onMouseDownCapture={onFocus}
      className={`relative flex min-h-0 shrink-0 flex-col bg-neutral-50/70 dark:bg-neutral-950 ${
        focused
          ? "border-r-2 border-r-[#ff9e64] shadow-[inset_0_2px_0_0_#ff9e64]"
          : "border-r border-neutral-200 dark:border-neutral-800/80"
      }`}
    >
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize side panel"
        onMouseDown={(e) => {
          e.preventDefault();
          setResizing(true);
        }}
        className={`group absolute inset-y-0 -right-1 z-20 w-2 cursor-col-resize ${
          resizing ? "bg-neutral-400/40 dark:bg-neutral-500/40" : ""
        }`}
      >
        <div className="mx-auto h-full w-px bg-transparent transition group-hover:bg-neutral-400 dark:group-hover:bg-neutral-500" />
      </div>

      <div className="shrink-0 space-y-2 border-b border-neutral-200/80 p-2.5 dark:border-neutral-800/80">
        <nav
          aria-label="Mode"
          className="@container flex gap-0.5 rounded-lg bg-neutral-200/70 p-0.5 dark:bg-neutral-900"
        >
          {MODES.map(({ id, label, icon: Icon, keys }) => (
            <Link
              key={id}
              to={modeHrefs[id]}
              title={`${label} (${keys})`}
              aria-current={mode === id ? "true" : undefined}
              className={`flex min-w-0 flex-auto items-center justify-center gap-1.5 rounded-md px-1 py-1 text-xs font-medium transition ${
                mode === id
                  ? "bg-white text-neutral-950 shadow-2xs dark:bg-neutral-800 dark:text-neutral-50"
                  : "text-neutral-500 hover:text-neutral-900 dark:text-neutral-400 dark:hover:text-neutral-100"
              }`}
            >
              {/* Four labels fit any panel width; their icons only fit a wider panel */}
              <Icon className="hidden h-3.5 w-3.5 shrink-0 @[19rem]:block" />
              <span className="truncate">{label}</span>
            </Link>
          ))}
        </nav>

        <form onSubmit={submit} className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400" />
          <input
            ref={searchInputRef}
            type="text"
            value={search.value}
            onChange={(e) => search.onChange(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                e.currentTarget.blur();
              }
            }}
            placeholder={search.placeholder}
            aria-label={search.placeholder}
            className="w-full rounded-md border border-neutral-200 bg-white py-1.5 pr-7 pl-8 text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-100 dark:placeholder:text-neutral-500 dark:focus:border-neutral-600"
          />
          {search.value && (
            <button
              type="button"
              onClick={() => search.onChange("")}
              aria-label="Clear search"
              className="absolute top-1/2 right-2 -translate-y-1/2 text-neutral-400 hover:text-neutral-700 dark:hover:text-neutral-200"
            >
              <X className="h-3 w-3" />
            </button>
          )}
        </form>
      </div>

      <div className="flex min-h-0 flex-1 flex-col">{children}</div>

      <ProjectMenu slug={slug} sourceCount={sourceCount} collapsed={false} />
    </aside>
  );
}
