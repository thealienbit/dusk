import { useEffect, useMemo, useRef, useState } from "react";
import { FolderGit2, FolderOpen, GitBranch, RefreshCw } from "lucide-react";
import type { DiscoveredGitRepo } from "../api";
import { touchField } from "./phone/styles";

interface RepoPathPickerProps {
  value: string;
  onChange: (value: string) => void;
  onSelectRepo: (repo: DiscoveredGitRepo) => void;
  onBrowse: () => void;
  browsing?: boolean;
  repos: DiscoveredGitRepo[];
  loadingRepos?: boolean;
  onRefreshRepos?: () => void;
  excludePaths?: string[];
  placeholder?: string;
}

export function RepoPathPicker({
  value,
  onChange,
  onSelectRepo,
  onBrowse,
  browsing = false,
  repos,
  loadingRepos = false,
  onRefreshRepos,
  excludePaths = [],
  placeholder = "Search local git repos or paste path…",
}: RepoPathPickerProps) {
  const [open, setOpen] = useState(false);
  const [highlightIdx, setHighlightIdx] = useState(0);
  const wrapperRef = useRef<HTMLDivElement | null>(null);

  const excludeSet = useMemo(
    () => new Set(excludePaths.map((p) => p.replace(/\/+$/, ""))),
    [excludePaths]
  );

  const matches = useMemo(() => {
    const q = value.trim().toLowerCase();
    const parts = q ? q.split(/\s+/) : [];
    return repos
      .filter((r) => {
        const norm = r.path.replace(/\/+$/, "");
        if (excludeSet.has(norm) && norm !== value.replace(/\/+$/, "")) return false;
        if (parts.length === 0) return true;
        const hay = `${r.name} ${r.slug} ${r.path}`.toLowerCase();
        return parts.every((p) => hay.includes(p));
      })
      .slice(0, 30);
  }, [repos, value, excludeSet]);

  useEffect(() => {
    setHighlightIdx(0);
  }, [value, matches.length]);

  useEffect(() => {
    if (!open) return;
    const onDocDown = (e: MouseEvent) => {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocDown);
    return () => document.removeEventListener("mousedown", onDocDown);
  }, [open]);

  const pickRepo = (repo: DiscoveredGitRepo) => {
    onSelectRepo(repo);
    setOpen(false);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!open && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      setOpen(true);
      return;
    }
    if (!open || matches.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setHighlightIdx((i) => (i + 1) % matches.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setHighlightIdx((i) => (i - 1 + matches.length) % matches.length);
    } else if (e.key === "Enter" && matches[highlightIdx]) {
      e.preventDefault();
      pickRepo(matches[highlightIdx]);
    } else if (e.key === "Escape") {
      e.stopPropagation();
      setOpen(false);
    }
  };

  return (
    <div ref={wrapperRef} className="relative flex-1 min-w-0">
      <div className="flex gap-2">
        <input
          type="text"
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
          value={value}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            onChange(e.target.value);
            setOpen(true);
          }}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          className={`min-w-0 flex-1 rounded-md border border-neutral-200 bg-white px-2.5 py-1.5 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 ${touchField}`}
        />
        {/* Its window opens on the computer that runs Dusk, out of reach of a phone */}
        <button
          type="button"
          disabled={browsing}
          onClick={onBrowse}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-neutral-200 bg-white px-2.5 py-1.5 text-xs font-medium text-neutral-700 transition hover:bg-neutral-100 disabled:opacity-50 phone:hidden dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
        >
          <FolderOpen className="h-3.5 w-3.5" />
          {browsing ? "Opening…" : "Browse…"}
        </button>
      </div>

      {open && (
        <div className="absolute right-0 left-0 z-40 mt-1.5 overflow-hidden rounded-lg border border-neutral-200 bg-white shadow-xl dark:border-neutral-700 dark:bg-neutral-950">
          <div className="flex items-center justify-between border-b border-neutral-200/80 bg-neutral-50/80 px-2.5 py-1.5 dark:border-neutral-800 dark:bg-neutral-900/70">
            <span className="text-[10.5px] font-medium text-neutral-500 dark:text-neutral-400">
              {loadingRepos
                ? "Scanning local git repositories…"
                : `Main git repositories (${matches.length})`}
            </span>
            {onRefreshRepos && (
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={onRefreshRepos}
                title="Re-scan machine for git repositories"
                className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10.5px] text-neutral-400 transition hover:bg-neutral-200/70 hover:text-neutral-800 phone:min-h-11 phone:px-3 phone:text-sm dark:hover:bg-neutral-800 dark:hover:text-neutral-200"
              >
                <RefreshCw className={`h-2.5 w-2.5 ${loadingRepos ? "animate-spin" : ""}`} />
                <span>Rescan</span>
              </button>
            )}
          </div>

          <ul className="max-h-56 overflow-y-auto p-1">
            {loadingRepos && matches.length === 0 ? (
              <li className="px-2.5 py-4 text-center text-xs text-neutral-400">
                Scanning…
              </li>
            ) : matches.length === 0 ? (
              <li className="px-2.5 py-4 text-center text-xs text-neutral-400">
                No matching main git repositories found. Paste a path
                <span className="phone:hidden"> or click Browse…</span>
              </li>
            ) : (
              matches.map((repo, idx) => {
                const active = idx === highlightIdx;
                return (
                  <li key={repo.path}>
                    <button
                      type="button"
                      onMouseEnter={() => setHighlightIdx(idx)}
                      onMouseDown={(e) => {
                        e.preventDefault();
                        pickRepo(repo);
                      }}
                      className={`flex w-full items-start gap-2 rounded-md px-2.5 py-1.5 text-left transition phone:min-h-12 phone:py-2 ${
                        active
                          ? "bg-neutral-900 text-white dark:bg-solid dark:text-neutral-950"
                          : "text-neutral-800 hover:bg-neutral-100 dark:text-neutral-200 dark:hover:bg-neutral-900"
                      }`}
                    >
                      <FolderGit2
                        className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${
                          active ? "opacity-90" : "text-neutral-400"
                        }`}
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate font-mono text-xs font-medium phone:text-[15px]">
                            {repo.name}
                          </span>
                          <span
                            className={`inline-flex items-center gap-0.5 rounded px-1 py-0.2 font-mono text-[10px] ${
                              active
                                ? "bg-white/15 text-white dark:bg-black/15 dark:text-neutral-950"
                                : "bg-neutral-100 text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400"
                            }`}
                          >
                            <GitBranch className="h-2.5 w-2.5" />
                            {repo.default_branch}
                          </span>
                          {repo.worktree_count > 1 && (
                            <span
                              className={`rounded px-1 py-0.2 font-mono text-[10px] ${
                                active
                                  ? "bg-white/15 text-white dark:bg-black/15 dark:text-neutral-950"
                                  : "bg-neutral-100 text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400"
                              }`}
                            >
                              {repo.worktree_count} wt
                            </span>
                          )}
                        </div>
                        <div
                          className={`truncate font-mono text-[10.5px] phone:text-xs ${
                            active ? "text-neutral-300 dark:text-neutral-600" : "text-neutral-400"
                          }`}
                        >
                          {repo.path}
                        </div>
                      </div>
                    </button>
                  </li>
                );
              })
            )}
          </ul>
        </div>
      )}
    </div>
  );
}
