import {
  Suspense,
  lazy,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Link, useParams } from "react-router-dom";
import {
  Check,
  Code2,
  Columns2,
  Copy,
  FileCode2,
  FileDiff,
  Folder,
  FolderGit2,
  FolderOpen,
  GitBranch,
  RefreshCw,
  Rows2,
  Search,
  WrapText,
} from "lucide-react";
import {
  api,
  type RepoChangeItem,
  type RepoChangesData,
  type RepoDiffData,
  type RepoFileData,
  type RepoFileMatch,
  type RepoTreeEntry,
  type WorktreeInfo,
} from "../api";
import type { MonacoHandle } from "../components/MonacoViewer";
import { subscribeDuskCommands } from "../keybindings";
import { useTheme } from "../theme";
import { useProjectHistory } from "./ProjectLayout";

const MonacoViewer = lazy(() => import("../components/MonacoViewer"));

function statusBadge(status: string) {
  switch (status) {
    case "M":
      return {
        label: "M",
        cls: "text-amber-600 dark:text-amber-400",
        dot: "bg-amber-500",
      };
    case "A":
    case "U":
      return {
        label: status,
        cls: "text-emerald-600 dark:text-emerald-400",
        dot: "bg-emerald-500",
      };
    case "D":
      return {
        label: "D",
        cls: "text-rose-600 dark:text-rose-400",
        dot: "bg-rose-500",
      };
    case "R":
      return {
        label: "R",
        cls: "text-sky-600 dark:text-sky-400",
        dot: "bg-sky-500",
      };
    default:
      return {
        label: status || "•",
        cls: "text-neutral-500 dark:text-neutral-400",
        dot: "bg-neutral-400",
      };
  }
}

function parentDir(path: string): string {
  const idx = path.lastIndexOf("/");
  return idx === -1 ? "" : path.slice(0, idx);
}

function fileName(path: string): string {
  const idx = path.lastIndexOf("/");
  return idx === -1 ? path : path.slice(idx + 1);
}

interface RepoFolderNodesProps {
  dir: string;
  depth: number;
  entriesByDir: Record<string, RepoTreeEntry[]>;
  expandedDirs: Set<string>;
  loadingDirs: Set<string>;
  activePath: string | null;
  cursorPath: string | null;
  changeStatusByPath: Map<string, string>;
  dirtyDirs: Set<string>;
  onToggleDir: (dirPath: string) => void;
  onSelectFile: (filePath: string) => void;
}

function RepoFolderNodes({
  dir,
  depth,
  entriesByDir,
  expandedDirs,
  loadingDirs,
  activePath,
  cursorPath,
  changeStatusByPath,
  dirtyDirs,
  onToggleDir,
  onSelectFile,
}: RepoFolderNodesProps) {
  const entries = entriesByDir[dir] || [];
  return (
    <ul className="space-y-0.5">
      {entries.map((entry) => {
        const isCursor = cursorPath === entry.path;
        if (entry.kind === "dir") {
          const isOpen = expandedDirs.has(entry.path);
          const isLoading = loadingDirs.has(entry.path);
          const hasDirtyChild = dirtyDirs.has(entry.path);
          return (
            <li key={entry.path}>
              <button
                type="button"
                data-code-item={entry.path}
                onClick={() => onToggleDir(entry.path)}
                style={{ paddingLeft: `${depth * 12 + 8}px` }}
                className={`flex w-full items-center gap-1.5 rounded-md py-1 pr-2 text-left text-xs text-neutral-700 transition hover:bg-neutral-200/60 hover:text-neutral-950 dark:text-neutral-300 dark:hover:bg-neutral-800/70 dark:hover:text-neutral-100 ${
                  isCursor ? "bg-neutral-200/80 ring-1 ring-[#ff9e64]/80 dark:bg-neutral-800" : ""
                }`}
              >
                {isOpen ? (
                  <FolderOpen className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                ) : (
                  <Folder className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                )}
                <span className="min-w-0 flex-1 truncate">{entry.name}</span>
                {isLoading && (
                  <span className="text-[10px] text-neutral-400">…</span>
                )}
                {!isLoading && hasDirtyChild && (
                  <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500/80" />
                )}
              </button>
              {isOpen && (
                <RepoFolderNodes
                  dir={entry.path}
                  depth={depth + 1}
                  entriesByDir={entriesByDir}
                  expandedDirs={expandedDirs}
                  loadingDirs={loadingDirs}
                  activePath={activePath}
                  cursorPath={cursorPath}
                  changeStatusByPath={changeStatusByPath}
                  dirtyDirs={dirtyDirs}
                  onToggleDir={onToggleDir}
                  onSelectFile={onSelectFile}
                />
              )}
            </li>
          );
        }

        const isActive = activePath === entry.path;
        const changeCode = changeStatusByPath.get(entry.path);
        const badge = changeCode ? statusBadge(changeCode) : null;
        return (
          <li key={entry.path}>
            <button
              type="button"
              data-code-item={entry.path}
              onClick={() => onSelectFile(entry.path)}
              style={{ paddingLeft: `${depth * 12 + 8}px` }}
              title={entry.path}
              className={`flex w-full items-center gap-1.5 rounded-md py-1 pr-2 text-left text-xs transition ${
                isActive
                  ? "bg-neutral-900 font-medium text-white dark:bg-neutral-100 dark:text-neutral-950"
                  : "text-neutral-600 hover:bg-neutral-200/60 hover:text-neutral-950 dark:text-neutral-400 dark:hover:bg-neutral-800/70 dark:hover:text-neutral-100"
              } ${isCursor ? "ring-1 ring-[#ff9e64]" : ""}`}
            >
              <FileCode2
                className={`h-3.5 w-3.5 shrink-0 ${
                  isActive ? "opacity-90" : "text-neutral-400"
                }`}
              />
              <span className="min-w-0 flex-1 truncate">{entry.name}</span>
              {badge && (
                <span
                  className={`font-mono text-[10px] font-semibold ${
                    isActive ? "opacity-90" : badge.cls
                  }`}
                >
                  {badge.label}
                </span>
              )}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

interface FlatCodeTreeRow {
  path: string;
  kind: "dir" | "file";
  parentDir: string | null;
}

function flattenRepoTree(
  dir: string,
  entriesByDir: Record<string, RepoTreeEntry[]>,
  expandedDirs: Set<string>,
  parent: string | null = null
): FlatCodeTreeRow[] {
  const rows: FlatCodeTreeRow[] = [];
  for (const entry of entriesByDir[dir] || []) {
    rows.push({ path: entry.path, kind: entry.kind, parentDir: parent });
    if (entry.kind === "dir" && expandedDirs.has(entry.path)) {
      rows.push(...flattenRepoTree(entry.path, entriesByDir, expandedDirs, entry.path));
    }
  }
  return rows;
}

export function SourceCodeView() {
  const { slug = "" } = useParams();
  const { theme } = useTheme();
  const { sources, activePane, setActivePane, setActiveCodeContext } = useProjectHistory();

  const repoNames = useMemo(() => Object.keys(sources), [sources]);
  const [selectedRepo, setSelectedRepo] = useState<string>("");
  const [worktreesByRepo, setWorktreesByRepo] = useState<Record<string, WorktreeInfo[]>>({});
  const [selectedWorktree, setSelectedWorktree] = useState<string>("");
  const [sidebarTab, setSidebarTab] = useState<"changes" | "files">("changes");
  const [diffBase, setDiffBase] = useState<"HEAD" | "tracked">("HEAD");

  const [changesData, setChangesData] = useState<RepoChangesData | null>(null);
  const [entriesByDir, setEntriesByDir] = useState<Record<string, RepoTreeEntry[]>>({});
  const [expandedDirs, setExpandedDirs] = useState<Set<string>>(() => new Set());
  const [loadingDirs, setLoadingDirs] = useState<Set<string>>(() => new Set());

  const [fileFilter, setFileFilter] = useState("");
  const [searchResults, setSearchResults] = useState<RepoFileMatch[] | null>(null);

  const [activePath, setActivePath] = useState<string | null>(null);
  const [cursorPath, setCursorPath] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<"code" | "diff">("code");
  const [sideBySide, setSideBySide] = useState(true);
  const [wordWrap, setWordWrap] = useState(false);

  const [fileData, setFileData] = useState<RepoFileData | null>(null);
  const [diffData, setDiffData] = useState<RepoDiffData | null>(null);
  const [viewerError, setViewerError] = useState<string | null>(null);
  const [loadingViewer, setLoadingViewer] = useState(false);
  const [copiedPath, setCopiedPath] = useState(false);

  const monacoHandleRef = useRef<MonacoHandle | null>(null);
  const filterInputRef = useRef<HTMLInputElement | null>(null);
  const explorerListRef = useRef<HTMLDivElement | null>(null);

  const [repoTick, setRepoTick] = useState(0);
  const triggerRefresh = useCallback(() => setRepoTick((t) => t + 1), []);

  // Select first available repo automatically
  useEffect(() => {
    if (repoNames.length === 0) {
      setSelectedRepo("");
      return;
    }
    if (!selectedRepo || !repoNames.includes(selectedRepo)) {
      setSelectedRepo(repoNames[0]);
    }
  }, [repoNames, selectedRepo]);

  // Discover all git worktrees for project repositories
  useEffect(() => {
    if (!slug) return;
    let active = true;
    api
      .projectWorktrees(slug)
      .then((res) => {
        if (active) setWorktreesByRepo(res.repos || {});
      })
      .catch(() => {
        // ignore
      });
    return () => {
      active = false;
    };
  }, [slug, sources, repoTick]);

  const repoWorktrees = useMemo(
    () => (selectedRepo ? worktreesByRepo[selectedRepo] || [] : []),
    [selectedRepo, worktreesByRepo]
  );

  // Keep selectedWorktree valid for the active repository
  useEffect(() => {
    if (!selectedRepo || repoWorktrees.length === 0) {
      setSelectedWorktree("");
      return;
    }
    if (!selectedWorktree || !repoWorktrees.some((w) => w.path === selectedWorktree)) {
      setSelectedWorktree(repoWorktrees[0].path);
    }
  }, [selectedRepo, repoWorktrees, selectedWorktree]);

  const activeWorktreeParam = selectedWorktree || undefined;

  // Reset per-repo / per-worktree UI state when switching repo or worktree
  useEffect(() => {
    setEntriesByDir({});
    setExpandedDirs(new Set());
    setActivePath(null);
    setFileData(null);
    setDiffData(null);
    setViewerError(null);
    setFileFilter("");
    setSearchResults(null);
  }, [slug, selectedRepo, selectedWorktree]);

  // Live SSE watcher for the selected repository + worktree
  useEffect(() => {
    if (!slug || !selectedRepo) return;
    const params = new URLSearchParams();
    if (activeWorktreeParam) params.set("worktree", activeWorktreeParam);
    const qs = params.toString();
    const es = new EventSource(
      `/api/projects/${encodeURIComponent(slug)}/sources/${encodeURIComponent(selectedRepo)}/watch${
        qs ? `?${qs}` : ""
      }`
    );
    const onChange = () => triggerRefresh();
    es.addEventListener("change", onChange);
    return () => {
      es.removeEventListener("change", onChange);
      es.close();
    };
  }, [slug, selectedRepo, activeWorktreeParam, triggerRefresh]);

  // Load git changes + root directory listing
  useEffect(() => {
    if (!slug || !selectedRepo) return;
    let active = true;

    Promise.all([
      api.sourceChanges(slug, selectedRepo, diffBase, activeWorktreeParam),
      api.sourceTree(slug, selectedRepo, "", activeWorktreeParam),
    ])
      .then(([changesRes, rootTree]) => {
        if (!active) return;
        setChangesData(changesRes);
        setEntriesByDir((prev) => ({ ...prev, "": rootTree.entries }));
        // On initial load when nothing is selected yet, pick the first changed file in diff mode,
        // or switch to Files tab if the repo is clean.
        setActivePath((current) => {
          if (current) return current;
          if (changesRes.changes.length > 0) {
            setSidebarTab("changes");
            setViewMode("diff");
            return changesRes.changes[0].path;
          }
          setSidebarTab("files");
          return null;
        });
      })
      .catch((err: Error) => {
        if (active) setViewerError(err.message);
      });

    return () => {
      active = false;
    };
  }, [slug, selectedRepo, activeWorktreeParam, diffBase, repoTick]);

  // Also refresh any currently expanded directories when repo changes on disk
  useEffect(() => {
    if (!slug || !selectedRepo || repoTick === 0 || expandedDirs.size === 0) return;
    let active = true;
    const dirs = Array.from(expandedDirs);
    Promise.all(
      dirs.map((d) =>
        api
          .sourceTree(slug, selectedRepo, d, activeWorktreeParam)
          .then((res) => [d, res.entries] as const)
          .catch(() => null)
      )
    ).then((pairs) => {
      if (!active) return;
      setEntriesByDir((prev) => {
        const next = { ...prev };
        for (const pair of pairs) {
          if (pair) next[pair[0]] = pair[1];
        }
        return next;
      });
    });
    return () => {
      active = false;
    };
  }, [slug, selectedRepo, activeWorktreeParam, repoTick, expandedDirs]);

  // Search files when filter input has text
  useEffect(() => {
    if (!slug || !selectedRepo) return;
    const q = fileFilter.trim();
    if (!q) {
      setSearchResults(null);
      return;
    }
    let active = true;
    const timer = window.setTimeout(() => {
      api
        .sourceFiles(slug, selectedRepo, q, 100, activeWorktreeParam)
        .then((res) => {
          if (active) setSearchResults(res.files);
        })
        .catch(() => {
          if (active) setSearchResults([]);
        });
    }, 150);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [slug, selectedRepo, activeWorktreeParam, fileFilter, repoTick]);

  // Load selected file or diff content
  useEffect(() => {
    if (!slug || !selectedRepo || !activePath) {
      setFileData(null);
      setDiffData(null);
      return;
    }
    let active = true;
    setViewerError(null);
    setLoadingViewer(true);

    if (viewMode === "diff") {
      api
        .sourceDiff(slug, selectedRepo, activePath, diffBase, activeWorktreeParam)
        .then((res) => {
          if (active) setDiffData(res);
        })
        .catch((err: Error) => {
          if (active) setViewerError(err.message);
        })
        .finally(() => {
          if (active) setLoadingViewer(false);
        });
    } else {
      api
        .sourceFile(slug, selectedRepo, activePath, activeWorktreeParam)
        .then((res) => {
          if (active) setFileData(res);
        })
        .catch((err: Error) => {
          if (active) setViewerError(err.message);
        })
        .finally(() => {
          if (active) setLoadingViewer(false);
        });
    }

    return () => {
      active = false;
    };
  }, [slug, selectedRepo, activeWorktreeParam, activePath, viewMode, diffBase, repoTick]);

  const handleToggleDir = useCallback(
    async (dirPath: string) => {
      setExpandedDirs((prev) => {
        const next = new Set(prev);
        if (next.has(dirPath)) next.delete(dirPath);
        else next.add(dirPath);
        return next;
      });
      if (!entriesByDir[dirPath] && slug && selectedRepo) {
        setLoadingDirs((prev) => new Set(prev).add(dirPath));
        try {
          const res = await api.sourceTree(slug, selectedRepo, dirPath, activeWorktreeParam);
          setEntriesByDir((prev) => ({ ...prev, [dirPath]: res.entries }));
        } catch {
          // ignore
        } finally {
          setLoadingDirs((prev) => {
            const next = new Set(prev);
            next.delete(dirPath);
            return next;
          });
        }
      }
    },
    [entriesByDir, slug, selectedRepo, activeWorktreeParam]
  );

  const changeStatusByPath = useMemo(() => {
    const map = new Map<string, string>();
    for (const ch of changesData?.changes || []) {
      map.set(ch.path, ch.status);
    }
    return map;
  }, [changesData]);

  const dirtyDirs = useMemo(() => {
    const dirs = new Set<string>();
    for (const ch of changesData?.changes || []) {
      const parts = ch.path.split("/");
      let acc = "";
      for (let i = 0; i < parts.length - 1; i += 1) {
        acc = acc ? `${acc}/${parts[i]}` : parts[i];
        dirs.add(acc);
      }
    }
    return dirs;
  }, [changesData]);

  const activeChange: RepoChangeItem | null = useMemo(() => {
    if (!activePath || !changesData) return null;
    return changesData.changes.find((c) => c.path === activePath) || null;
  }, [activePath, changesData]);

  const handleSelectChange = useCallback((item: RepoChangeItem) => {
    setActivePath(item.path);
    setCursorPath(item.path);
    setViewMode("diff");
  }, []);

  const handleSelectFile = useCallback((path: string) => {
    setActivePath(path);
    setCursorPath(path);
    setViewMode("code");
  }, []);

  // Expose current code view state to ProjectLayout (for Space fp, Space aa, Space ff)
  useEffect(() => {
    setActiveCodeContext({
      repo: selectedRepo || null,
      worktree: activeWorktreeParam || null,
      path: activePath,
      openFile: (path: string) => {
        setActivePath(path);
        setCursorPath(path);
        setViewMode("code");
        setActivePane("main");
      },
    });
    return () => setActiveCodeContext(null);
  }, [selectedRepo, activeWorktreeParam, activePath, setActiveCodeContext, setActivePane]);

  const flatFileRows = useMemo(
    () => flattenRepoTree("", entriesByDir, expandedDirs),
    [entriesByDir, expandedDirs]
  );

  // Scroll keyboard cursor row into view inside explorer rail
  useEffect(() => {
    if (activePane !== "sidebar" || !cursorPath || !explorerListRef.current) return;
    const el = explorerListRef.current.querySelector<HTMLElement>(
      `[data-code-item="${CSS.escape(cursorPath)}"]`
    );
    el?.scrollIntoView({ block: "nearest" });
  }, [activePane, cursorPath]);

  // Subscribe to Dusk keyboard commands for Source Code view
  useEffect(() => {
    return subscribeDuskCommands((cmd) => {
      if (cmd.type === "code:toggle-diff-layout") {
        setSideBySide((s) => !s);
        return;
      }
      if (cmd.type === "code:diff-nav") {
        monacoHandleRef.current?.goToDiff(cmd.dir);
        return;
      }
      if (cmd.type === "code:select-worktree") {
        setSelectedRepo(cmd.repo);
        setSelectedWorktree(cmd.worktree);
        return;
      }
      if (cmd.type === "code:select-repo") {
        setSelectedRepo(cmd.repo);
        return;
      }
      if (cmd.type === "mode:code" && cmd.tab) {
        setSidebarTab(cmd.tab);
        setActivePane("sidebar");
        return;
      }
      if (cmd.type === "nav:search") {
        setSidebarTab("files");
        setActivePane("sidebar");
        window.setTimeout(() => filterInputRef.current?.focus(), 20);
        return;
      }

      // Main pane scrolling via Monaco handle
      if (activePane === "main") {
        if (cmd.type === "scroll:lines") {
          monacoHandleRef.current?.scrollLines(cmd.delta);
          return;
        }
        if (cmd.type === "scroll:half-page") {
          monacoHandleRef.current?.scrollHalfPage(cmd.dir);
          return;
        }
        if (cmd.type === "scroll:edge") {
          if (cmd.edge === "top") monacoHandleRef.current?.scrollToTop();
          else monacoHandleRef.current?.scrollToBottom();
          return;
        }
      }

      // Sidebar rail list/tree navigation
      if (activePane === "sidebar") {
        if (sidebarTab === "changes") {
          const items = changesData?.changes || [];
          if (items.length === 0) return;
          const idx = Math.max(
            0,
            items.findIndex((c) => c.path === (cursorPath || activePath))
          );
          if (cmd.type === "tree:move") {
            const next = Math.max(0, Math.min(items.length - 1, idx + cmd.delta));
            setCursorPath(items[next].path);
          } else if (cmd.type === "scroll:edge") {
            const next = cmd.edge === "top" ? 0 : items.length - 1;
            setCursorPath(items[next].path);
          } else if (cmd.type === "tree:open") {
            const item = items[idx];
            if (item) handleSelectChange(item);
          }
          return;
        }

        // Files tab
        if (searchResults !== null) {
          if (searchResults.length === 0) return;
          const idx = Math.max(
            0,
            searchResults.findIndex((m) => m.path === (cursorPath || activePath))
          );
          if (cmd.type === "tree:move") {
            const next = Math.max(0, Math.min(searchResults.length - 1, idx + cmd.delta));
            setCursorPath(searchResults[next].path);
          } else if (cmd.type === "scroll:edge") {
            const next = cmd.edge === "top" ? 0 : searchResults.length - 1;
            setCursorPath(searchResults[next].path);
          } else if (cmd.type === "tree:open") {
            const item = searchResults[idx];
            if (item) handleSelectFile(item.path);
          }
          return;
        }

        if (flatFileRows.length === 0) return;
        const idx = Math.max(
          0,
          flatFileRows.findIndex((r) => r.path === (cursorPath || activePath))
        );
        if (cmd.type === "tree:move") {
          const next = Math.max(0, Math.min(flatFileRows.length - 1, idx + cmd.delta));
          setCursorPath(flatFileRows[next].path);
        } else if (cmd.type === "scroll:edge") {
          const next = cmd.edge === "top" ? 0 : flatFileRows.length - 1;
          setCursorPath(flatFileRows[next].path);
        } else if (cmd.type === "tree:open") {
          const row = flatFileRows[idx];
          if (!row) return;
          if (row.kind === "dir") {
            if (!expandedDirs.has(row.path)) void handleToggleDir(row.path);
          } else {
            handleSelectFile(row.path);
          }
        } else if (cmd.type === "tree:collapse") {
          const row = flatFileRows[idx];
          if (!row) return;
          if (row.kind === "dir" && expandedDirs.has(row.path)) {
            void handleToggleDir(row.path);
          } else if (row.parentDir) {
            setCursorPath(row.parentDir);
          }
        }
      }
    });
  }, [
    activePane,
    sidebarTab,
    changesData,
    cursorPath,
    activePath,
    searchResults,
    flatFileRows,
    expandedDirs,
    handleSelectChange,
    handleSelectFile,
    handleToggleDir,
    setActivePane,
  ]);

  const handleCopyPath = () => {
    if (!activePath) return;
    navigator.clipboard?.writeText(activePath).catch(() => {});
    setCopiedPath(true);
    window.setTimeout(() => setCopiedPath(false), 1400);
  };

  if (repoNames.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
        <div className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-neutral-200 bg-neutral-50 text-neutral-500 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-400">
          <FolderGit2 className="h-5 w-5" />
        </div>
        <h2 className="mt-4 text-sm font-semibold text-neutral-900 dark:text-neutral-100">
          No source repositories linked yet
        </h2>
        <p className="mt-1 max-w-sm text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
          Link a local git repository to this project to browse source files and review live AI agent diffs here.
        </p>
        <Link
          to={`/projects/${encodeURIComponent(slug)}/sources`}
          className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-950 dark:hover:bg-neutral-200"
        >
          Manage Sources
        </Link>
      </div>
    );
  }

  const changeCount = changesData?.changes.length || 0;
  const activeLanguage =
    (viewMode === "diff" ? diffData?.language : fileData?.language) || "plaintext";
  const isBinary = viewMode === "diff" ? Boolean(diffData?.binary) : Boolean(fileData?.binary);

  return (
    <div className="flex min-h-0 flex-1 overflow-hidden">
      {/* Repo Explorer & Changes Rail */}
      <div
        ref={explorerListRef}
        onMouseDownCapture={() => setActivePane("sidebar")}
        className={`flex w-72 shrink-0 flex-col bg-neutral-50/40 dark:bg-neutral-950/60 ${
          activePane === "sidebar"
            ? "border-r-2 border-r-[#ff9e64] shadow-[inset_0_2px_0_0_#ff9e64]"
            : "border-r border-neutral-200 dark:border-neutral-800"
        }`}
      >
        {/* Repo picker + branch info */}
        <div className="border-b border-neutral-200/80 p-3 dark:border-neutral-800/80">
          <div className="flex items-center gap-1.5">
            <FolderGit2 className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
            <select
              value={selectedRepo}
              onChange={(e) => setSelectedRepo(e.target.value)}
              aria-label="Select source repository"
              className="min-w-0 flex-1 rounded-md border border-neutral-200 bg-white px-2 py-1 text-xs font-medium text-neutral-900 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-100"
            >
              {repoNames.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={triggerRefresh}
              title="Refresh repository state"
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>

          {repoWorktrees.length > 0 && (
            <div className="mt-2 flex items-center gap-1.5">
              <GitBranch className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
              <select
                value={selectedWorktree}
                onChange={(e) => setSelectedWorktree(e.target.value)}
                aria-label="Select git worktree"
                title={selectedWorktree || undefined}
                className="min-w-0 flex-1 rounded-md border border-neutral-200 bg-white px-2 py-1 font-mono text-[11px] text-neutral-700 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300"
              >
                {repoWorktrees.map((wt) => {
                  const branch =
                    wt.branch || (wt.detached ? `detached @ ${wt.head || "?"}` : wt.name);
                  const suffix = wt.is_main ? "main" : wt.name;
                  return (
                    <option key={wt.path} value={wt.path}>
                      {branch} ({suffix}){wt.head ? ` · ${wt.head}` : ""}
                    </option>
                  );
                })}
              </select>
            </div>
          )}

          {/* Sub-tabs: Changes vs Files */}
          <div className="mt-2.5 grid grid-cols-2 gap-1 rounded-lg bg-neutral-200/70 p-0.5 dark:bg-neutral-900">
            <button
              type="button"
              onClick={() => setSidebarTab("changes")}
              className={`flex items-center justify-center gap-1.5 rounded-md py-1 text-xs font-medium transition ${
                sidebarTab === "changes"
                  ? "bg-white text-neutral-950 shadow-2xs dark:bg-neutral-800 dark:text-neutral-50"
                  : "text-neutral-500 hover:text-neutral-800 dark:text-neutral-400 dark:hover:text-neutral-200"
              }`}
            >
              <FileDiff className="h-3.5 w-3.5" />
              <span>Changes</span>
              {changeCount > 0 && (
                <span className="rounded-full bg-amber-500/15 px-1.5 py-0.2 font-mono text-[10px] text-amber-700 dark:text-amber-300">
                  {changeCount}
                </span>
              )}
            </button>
            <button
              type="button"
              onClick={() => setSidebarTab("files")}
              className={`flex items-center justify-center gap-1.5 rounded-md py-1 text-xs font-medium transition ${
                sidebarTab === "files"
                  ? "bg-white text-neutral-950 shadow-2xs dark:bg-neutral-800 dark:text-neutral-50"
                  : "text-neutral-500 hover:text-neutral-800 dark:text-neutral-400 dark:hover:text-neutral-200"
              }`}
            >
              <Code2 className="h-3.5 w-3.5" />
              <span>Files</span>
            </button>
          </div>
        </div>

        {/* Changes list OR Files browser */}
        {sidebarTab === "changes" ? (
          <div className="flex min-h-0 flex-1 flex-col">
            {changesData?.is_git_repo && (
              <div className="flex items-center justify-between gap-2 border-b border-neutral-200/70 px-3 py-2 text-[11px] dark:border-neutral-800/70">
                <div className="inline-flex items-center gap-1 rounded-md border border-neutral-200 bg-white p-0.5 dark:border-neutral-800 dark:bg-neutral-900">
                  <button
                    type="button"
                    onClick={() => setDiffBase("HEAD")}
                    className={`rounded px-1.5 py-0.5 font-mono text-[10px] transition ${
                      diffBase === "HEAD"
                        ? "bg-neutral-900 text-white dark:bg-neutral-100 dark:text-neutral-950"
                        : "text-neutral-500 hover:text-neutral-800 dark:text-neutral-400"
                    }`}
                  >
                    vs HEAD
                  </button>
                  <button
                    type="button"
                    onClick={() => setDiffBase("tracked")}
                    className={`rounded px-1.5 py-0.5 font-mono text-[10px] transition ${
                      diffBase === "tracked"
                        ? "bg-neutral-900 text-white dark:bg-neutral-100 dark:text-neutral-950"
                        : "text-neutral-500 hover:text-neutral-800 dark:text-neutral-400"
                    }`}
                  >
                    vs {changesData.tracked_branch || "main"}
                  </button>
                </div>
                {changeCount > 0 && (
                  <span className="font-mono text-[10px]">
                    <span className="text-emerald-600 dark:text-emerald-400">
                      +{changesData.total_additions}
                    </span>{" "}
                    <span className="text-rose-600 dark:text-rose-400">
                      -{changesData.total_deletions}
                    </span>
                  </span>
                )}
              </div>
            )}

            <div className="flex-1 overflow-y-auto p-2">
              {!changesData?.is_git_repo ? (
                <p className="px-2 py-6 text-center text-xs text-neutral-400">
                  This source folder is not a git repository. Switch to <strong>Files</strong> to browse it.
                </p>
              ) : changeCount === 0 ? (
                <div className="px-3 py-8 text-center">
                  <p className="text-xs font-medium text-neutral-700 dark:text-neutral-300">
                    Working tree clean
                  </p>
                  <p className="mt-1 text-[11px] leading-relaxed text-neutral-400">
                    No changes compared to <code className="font-mono">{changesData.base_label}</code>. Edits made by your AI agent will appear here live.
                  </p>
                </div>
              ) : (
                <ul className="space-y-0.5">
                  {changesData.changes.map((item) => {
                    const isActive = activePath === item.path && viewMode === "diff";
                    const isCursor = activePane === "sidebar" && cursorPath === item.path;
                    const badge = statusBadge(item.status);
                    const dir = parentDir(item.path);
                    return (
                      <li key={item.path}>
                        <button
                          type="button"
                          data-code-item={item.path}
                          onClick={() => handleSelectChange(item)}
                          title={item.path}
                          className={`flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left transition ${
                            isActive
                              ? "bg-neutral-900 text-white dark:bg-neutral-100 dark:text-neutral-950"
                              : "text-neutral-700 hover:bg-neutral-200/60 dark:text-neutral-300 dark:hover:bg-neutral-800/70"
                          } ${isCursor ? "ring-1 ring-[#ff9e64]" : ""}`}
                        >
                          <span
                            className={`mt-0.5 w-3.5 shrink-0 font-mono text-[11px] font-semibold ${
                              isActive ? "opacity-90" : badge.cls
                            }`}
                          >
                            {badge.label}
                          </span>
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-xs font-medium">
                              {fileName(item.path)}
                            </div>
                            {dir && (
                              <div
                                className={`truncate font-mono text-[10px] ${
                                  isActive
                                    ? "text-neutral-300 dark:text-neutral-600"
                                    : "text-neutral-400"
                                }`}
                              >
                                {dir}
                              </div>
                            )}
                          </div>
                          {(item.additions > 0 || item.deletions > 0) && (
                            <span
                              className={`shrink-0 font-mono text-[10px] ${
                                isActive ? "opacity-80" : ""
                              }`}
                            >
                              {item.additions > 0 && (
                                <span
                                  className={
                                    isActive ? "" : "text-emerald-600 dark:text-emerald-400"
                                  }
                                >
                                  +{item.additions}
                                </span>
                              )}
                              {item.deletions > 0 && (
                                <span
                                  className={`ml-1 ${
                                    isActive ? "" : "text-rose-600 dark:text-rose-400"
                                  }`}
                                >
                                  -{item.deletions}
                                </span>
                              )}
                            </span>
                          )}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>
        ) : (
          <div className="flex min-h-0 flex-1 flex-col">
            <div className="border-b border-neutral-200/70 p-2 dark:border-neutral-800/70">
              <div className="relative">
                <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400" />
                <input
                  ref={filterInputRef}
                  type="search"
                  value={fileFilter}
                  onChange={(e) => setFileFilter(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") {
                      e.preventDefault();
                      filterInputRef.current?.blur();
                    }
                  }}
                  placeholder="Filter files…"
                  className="w-full rounded-md border border-neutral-200 bg-white py-1 pr-2.5 pl-8 text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-100 dark:placeholder:text-neutral-500"
                />
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-2">
              {searchResults !== null ? (
                searchResults.length === 0 ? (
                  <p className="px-2 py-4 text-center text-xs text-neutral-400">
                    No matching files
                  </p>
                ) : (
                  <ul className="space-y-0.5">
                    {searchResults.map((match) => {
                      const isActive = activePath === match.path;
                      const isCursor = activePane === "sidebar" && cursorPath === match.path;
                      const changeCode = changeStatusByPath.get(match.path);
                      const badge = changeCode ? statusBadge(changeCode) : null;
                      const dir = parentDir(match.path);
                      return (
                        <li key={match.path}>
                          <button
                            type="button"
                            data-code-item={match.path}
                            onClick={() => handleSelectFile(match.path)}
                            title={match.path}
                            className={`flex w-full items-center gap-1.5 rounded-md px-2 py-1.5 text-left transition ${
                              isActive
                                ? "bg-neutral-900 text-white dark:bg-neutral-100 dark:text-neutral-950"
                                : "text-neutral-700 hover:bg-neutral-200/60 dark:text-neutral-300 dark:hover:bg-neutral-800/70"
                            } ${isCursor ? "ring-1 ring-[#ff9e64]" : ""}`}
                          >
                            <FileCode2 className="h-3.5 w-3.5 shrink-0 opacity-70" />
                            <div className="min-w-0 flex-1">
                              <div className="truncate text-xs font-medium">{match.name}</div>
                              {dir && (
                                <div
                                  className={`truncate font-mono text-[10px] ${
                                    isActive
                                      ? "text-neutral-300 dark:text-neutral-600"
                                      : "text-neutral-400"
                                  }`}
                                >
                                  {dir}
                                </div>
                              )}
                            </div>
                            {badge && (
                              <span
                                className={`font-mono text-[10px] font-semibold ${
                                  isActive ? "" : badge.cls
                                }`}
                              >
                                {badge.label}
                              </span>
                            )}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )
              ) : (
                <RepoFolderNodes
                  dir=""
                  depth={0}
                  entriesByDir={entriesByDir}
                  expandedDirs={expandedDirs}
                  loadingDirs={loadingDirs}
                  activePath={activePath}
                  cursorPath={activePane === "sidebar" ? cursorPath : null}
                  changeStatusByPath={changeStatusByPath}
                  dirtyDirs={dirtyDirs}
                  onToggleDir={handleToggleDir}
                  onSelectFile={handleSelectFile}
                />
              )}
            </div>
          </div>
        )}
      </div>

      {/* Main Monaco Code / Diff Viewport */}
      <div
        onMouseDownCapture={() => setActivePane("main")}
        className={`flex min-w-0 flex-1 flex-col bg-white dark:bg-[#0a0a0a] ${
          activePane === "main" ? "shadow-[inset_0_2px_0_0_#ff9e64]" : ""
        }`}
      >
        {activePath ? (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-200 bg-neutral-50/60 px-4 py-2 dark:border-neutral-800 dark:bg-neutral-950">
              <div className="flex min-w-0 items-center gap-2">
                <span className="truncate font-mono text-xs text-neutral-800 dark:text-neutral-200">
                  <span className="text-neutral-400">{selectedRepo}/</span>
                  {activePath}
                </span>
                {activeChange && (
                  <span
                    className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                      statusBadge(activeChange.status).cls
                    } bg-neutral-200/70 dark:bg-neutral-800`}
                  >
                    {activeChange.status}
                  </span>
                )}
                <button
                  type="button"
                  onClick={handleCopyPath}
                  title="Copy relative file path"
                  className="inline-flex h-6 w-6 items-center justify-center rounded text-neutral-400 transition hover:bg-neutral-200/70 hover:text-neutral-800 dark:hover:bg-neutral-800 dark:hover:text-neutral-200"
                >
                  {copiedPath ? (
                    <Check className="h-3.5 w-3.5 text-emerald-500" />
                  ) : (
                    <Copy className="h-3.5 w-3.5" />
                  )}
                </button>
              </div>

              <div className="flex items-center gap-2">
                {changesData?.is_git_repo && (activeChange || viewMode === "diff") && (
                  <div className="inline-flex rounded-md border border-neutral-200 bg-white p-0.5 text-[11px] dark:border-neutral-800 dark:bg-neutral-900">
                    <button
                      type="button"
                      onClick={() => setViewMode("code")}
                      className={`rounded px-2 py-0.5 font-medium transition ${
                        viewMode === "code"
                          ? "bg-neutral-900 text-white dark:bg-neutral-100 dark:text-neutral-950"
                          : "text-neutral-500 hover:text-neutral-800 dark:text-neutral-400"
                      }`}
                    >
                      File
                    </button>
                    <button
                      type="button"
                      onClick={() => setViewMode("diff")}
                      className={`rounded px-2 py-0.5 font-medium transition ${
                        viewMode === "diff"
                          ? "bg-neutral-900 text-white dark:bg-neutral-100 dark:text-neutral-950"
                          : "text-neutral-500 hover:text-neutral-800 dark:text-neutral-400"
                      }`}
                    >
                      Diff
                    </button>
                  </div>
                )}

                {viewMode === "diff" && (
                  <button
                    type="button"
                    onClick={() => setSideBySide((s) => !s)}
                    title={sideBySide ? "Switch to inline diff" : "Switch to side-by-side diff"}
                    className="inline-flex items-center gap-1 rounded-md border border-neutral-200 bg-white px-2 py-1 text-[11px] font-medium text-neutral-600 transition hover:border-neutral-300 hover:text-neutral-900 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:border-neutral-700"
                  >
                    {sideBySide ? (
                      <>
                        <Columns2 className="h-3.5 w-3.5" />
                        <span>Split</span>
                      </>
                    ) : (
                      <>
                        <Rows2 className="h-3.5 w-3.5" />
                        <span>Inline</span>
                      </>
                    )}
                  </button>
                )}

                <button
                  type="button"
                  onClick={() => setWordWrap((w) => !w)}
                  title={wordWrap ? "Disable word wrap" : "Enable word wrap"}
                  className={`inline-flex h-6 w-6 items-center justify-center rounded-md border text-xs transition ${
                    wordWrap
                      ? "border-neutral-900 bg-neutral-900 text-white dark:border-neutral-100 dark:bg-neutral-100 dark:text-neutral-950"
                      : "border-neutral-200 bg-white text-neutral-500 hover:text-neutral-900 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-400"
                  }`}
                >
                  <WrapText className="h-3.5 w-3.5" />
                </button>

                <span className="hidden rounded border border-neutral-200 px-1.5 py-0.5 font-mono text-[10px] text-neutral-400 sm:inline dark:border-neutral-800">
                  {activeLanguage}
                </span>
                <span className="rounded bg-neutral-200/70 px-1.5 py-0.5 text-[10px] font-medium text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400">
                  Read-only
                </span>
              </div>
            </div>

            {viewerError ? (
              <div className="m-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
                {viewerError}
              </div>
            ) : isBinary ? (
              <div className="flex flex-1 items-center justify-center text-xs text-neutral-400">
                Binary file preview is not supported.
              </div>
            ) : (
              <div className="relative min-h-0 flex-1">
                {loadingViewer && !fileData && !diffData && (
                  <div className="flex h-full items-center justify-center text-xs text-neutral-400">
                    Loading…
                  </div>
                )}
                {((viewMode === "code" && fileData) || (viewMode === "diff" && diffData)) && (
                  <Suspense
                    fallback={
                      <div className="flex h-full items-center justify-center text-xs text-neutral-400">
                        Loading Monaco viewer…
                      </div>
                    }
                  >
                    <MonacoViewer
                      key={`${selectedRepo}:${selectedWorktree}:${viewMode}:${activePath}`}
                      mode={viewMode}
                      language={activeLanguage}
                      theme={theme}
                      code={fileData?.content || ""}
                      original={diffData?.original || ""}
                      modified={diffData?.modified || ""}
                      sideBySide={sideBySide}
                      wordWrap={wordWrap}
                      onReady={(h) => {
                        monacoHandleRef.current = h;
                      }}
                    />
                  </Suspense>
                )}
              </div>
            )}
          </>
        ) : (
          <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
            <FileCode2 className="h-8 w-8 text-neutral-300 dark:text-neutral-700" />
            <p className="mt-3 text-sm font-medium text-neutral-700 dark:text-neutral-300">
              Select a file or diff to review
            </p>
            <p className="mt-1 max-w-xs text-xs text-neutral-400">
              Browse files in <span className="font-mono">{selectedRepo}</span> or watch live git diffs as your AI agent makes changes.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
