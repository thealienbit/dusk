import { useEffect, useMemo, useRef, useState } from "react";
import {
  FileCode2,
  FileText,
  FolderGit2,
  GitBranch,
  Layers,
  Search,
  type LucideIcon,
} from "lucide-react";

export interface PaletteItem {
  id: string;
  title: string;
  subtitle?: string;
  badge?: string;
  icon?: "file" | "code" | "project" | "worktree" | "repo";
  /** What is open now. Phones mark it in the list. */
  current?: boolean;
  onSelect: () => void;
}

interface CommandPaletteProps {
  title: string;
  placeholder: string;
  items: PaletteItem[];
  loading?: boolean;
  onQueryChange?: (q: string) => void;
  onClose: () => void;
}

export function paletteIcon(kind?: PaletteItem["icon"]): LucideIcon {
  switch (kind) {
    case "code":
      return FileCode2;
    case "project":
      return Layers;
    case "worktree":
      return GitBranch;
    case "repo":
      return FolderGit2;
    default:
      return FileText;
  }
}

/** The items that contain every word of the query. */
export function matchPaletteItems(items: PaletteItem[], query: string): PaletteItem[] {
  const q = query.trim().toLowerCase();
  if (!q) return items;
  const parts = q.split(/\s+/);
  return items.filter((item) => {
    const hay = `${item.title} ${item.subtitle || ""} ${item.badge || ""}`.toLowerCase();
    return parts.every((p) => hay.includes(p));
  });
}

export function CommandPalette({
  title,
  placeholder,
  items,
  loading = false,
  onQueryChange,
  onClose,
}: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [selectedIdx, setSelectedIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const listRef = useRef<HTMLUListElement | null>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    onQueryChange?.(query);
  }, [query, onQueryChange]);

  const filtered = useMemo(
    () => (onQueryChange ? items : matchPaletteItems(items, query)),
    [items, query, onQueryChange]
  );

  useEffect(() => {
    setSelectedIdx(0);
  }, [query, filtered.length]);

  useEffect(() => {
    const activeEl = listRef.current?.querySelector<HTMLElement>('[data-selected="true"]');
    activeEl?.scrollIntoView({ block: "nearest" });
  }, [selectedIdx]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape" || (e.ctrlKey && e.key === "[")) {
      e.preventDefault();
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key === "ArrowDown" || (e.ctrlKey && e.key.toLowerCase() === "n") || (e.ctrlKey && e.key.toLowerCase() === "j")) {
      e.preventDefault();
      setSelectedIdx((i) => (filtered.length === 0 ? 0 : (i + 1) % filtered.length));
      return;
    }
    if (e.key === "ArrowUp" || (e.ctrlKey && e.key.toLowerCase() === "p") || (e.ctrlKey && e.key.toLowerCase() === "k")) {
      e.preventDefault();
      setSelectedIdx((i) =>
        filtered.length === 0 ? 0 : (i - 1 + filtered.length) % filtered.length
      );
      return;
    }
    if (e.key === "Enter") {
      e.preventDefault();
      const chosen = filtered[selectedIdx];
      if (chosen) {
        onClose();
        chosen.onSelect();
      }
    }
  };

  return (
    <div
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 pt-[12vh] px-4 backdrop-blur-xs"
    >
      <div
        onKeyDown={handleKeyDown}
        className="flex w-full max-w-xl flex-col overflow-hidden rounded-xl border border-neutral-200 bg-white shadow-2xl dark:border-neutral-800 dark:bg-neutral-950"
      >
        <div className="flex items-center gap-2.5 border-b border-neutral-200 px-3.5 py-2.5 dark:border-neutral-800">
          <Search className="h-4 w-4 shrink-0 text-neutral-400" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={placeholder}
            className="min-w-0 flex-1 bg-transparent text-sm text-neutral-950 placeholder:text-neutral-400 focus:outline-none dark:text-neutral-50 dark:placeholder:text-neutral-500"
          />
          <span className="shrink-0 rounded bg-neutral-100 px-1.5 py-0.5 font-mono text-[10px] text-neutral-500 dark:bg-neutral-900 dark:text-neutral-400">
            {title}
          </span>
        </div>

        <ul ref={listRef} className="max-h-80 overflow-y-auto p-1.5">
          {loading ? (
            <li className="px-3 py-6 text-center text-xs text-neutral-400">Loading…</li>
          ) : filtered.length === 0 ? (
            <li className="px-3 py-6 text-center text-xs text-neutral-400">No matches</li>
          ) : (
            filtered.map((item, idx) => {
              const selected = idx === selectedIdx;
              const Icon = paletteIcon(item.icon);
              return (
                <li key={item.id} data-selected={selected ? "true" : undefined}>
                  <button
                    type="button"
                    onMouseEnter={() => setSelectedIdx(idx)}
                    onClick={() => {
                      onClose();
                      item.onSelect();
                    }}
                    className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left transition ${
                      selected
                        ? "bg-neutral-900 text-white dark:bg-solid dark:text-neutral-950"
                        : "text-neutral-700 hover:bg-neutral-100 dark:text-neutral-300 dark:hover:bg-neutral-900"
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-xs font-medium">{item.title}</div>
                      {item.subtitle && (
                        <div
                          className={`truncate font-mono text-[10.5px] ${
                            selected
                              ? "text-neutral-300 dark:text-neutral-600"
                              : "text-neutral-400"
                          }`}
                        >
                          {item.subtitle}
                        </div>
                      )}
                    </div>
                    {item.badge && (
                      <span
                        className={`shrink-0 rounded px-1.5 py-0.5 font-mono text-[10px] ${
                          selected
                            ? "bg-white/15 text-white dark:bg-black/15 dark:text-neutral-950"
                            : "bg-neutral-100 text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400"
                        }`}
                      >
                        {item.badge}
                      </span>
                    )}
                  </button>
                </li>
              );
            })
          )}
        </ul>

        <div className="flex items-center justify-between border-t border-neutral-200/80 bg-neutral-50/70 px-3.5 py-1.5 font-mono text-[10px] text-neutral-400 dark:border-neutral-800 dark:bg-neutral-900/50">
          <span>↑/↓ or Ctrl+j/k to move</span>
          <span>Enter to open · Esc to close</span>
        </div>
      </div>
    </div>
  );
}
