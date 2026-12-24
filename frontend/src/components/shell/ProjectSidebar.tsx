import { useEffect, useState, type FormEvent, type ReactNode, type RefObject } from "react";
import { Search, X } from "lucide-react";

export const SIDEBAR_DEFAULT_WIDTH = 280;
export const SIDEBAR_MIN_WIDTH = 240;
export const SIDEBAR_MAX_WIDTH = 520;

interface ProjectSidebarProps {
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
 * The one side panel shared by Docs, Code, Runtime and Diagrams: search on top, and the mode's
 * own scrolling content below. Nothing is shown in its place while it is collapsed.
 */
export function ProjectSidebar({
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

      <div className="shrink-0 border-b border-neutral-200/80 p-2.5 dark:border-neutral-800/80">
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
    </aside>
  );
}
