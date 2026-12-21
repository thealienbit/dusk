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
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  Columns2,
  Copy,
  FileCode2,
  Files,
  Folder,
  FolderGit2,
  FolderOpen,
  GitBranch,
  RefreshCw,
  RotateCw,
  Rows2,
  Search,
  Settings,
  Terminal,
  WrapText,
  X,
} from "lucide-react";
import {
  api,
  type RepoChangeItem,
  type RepoChangesData,
  type RepoDiffData,
  type RepoFileData,
  type RepoFileMatch,
  type RepoTreeEntry,
  type TerminalSessionInfo,
  type WorktreeDefaultInfo,
  type WorktreeInfo,
} from "../api";
import type { CodeViewerHandle } from "../components/CodeMirrorViewer";
import type { XtermHandle } from "../components/XtermPane";
import { subscribeDuskCommands } from "../keybindings";
import { useSettings } from "../settings";
import { useTheme } from "../theme";
import { useProjectHistory } from "./ProjectLayout";

const CodeMirrorViewer = lazy(() => import("../components/CodeMirrorViewer"));
const XtermPane = lazy(() => import("../components/XtermPane"));

function statusBadge(status: string) {
  switch (status) {
    case "M":
      return {
        label: "M",
        cls: "text-amber-600 dark:text-amber-400",
        nameCls: "text-amber-700 dark:text-amber-300",
        dot: "bg-amber-500",
      };
    case "A":
    case "U":
      return {
        label: status,
        cls: "text-emerald-600 dark:text-emerald-400",
        nameCls: "text-emerald-700 dark:text-emerald-300",
        dot: "bg-emerald-500",
      };
    case "D":
      return {
        label: "D",
        cls: "text-rose-600 dark:text-rose-400",
        nameCls: "text-rose-700 line-through dark:text-rose-300",
        dot: "bg-rose-500",
      };
    case "R":
      return {
        label: "R",
        cls: "text-sky-600 dark:text-sky-400",
        nameCls: "text-sky-700 dark:text-sky-300",
        dot: "bg-sky-500",
      };
    default:
      return {
        label: status || "•",
        cls: "text-neutral-500 dark:text-neutral-400",
        nameCls: "",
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

function formatWorktreeLabel(wt: WorktreeInfo): string {
  const branch = wt.branch || (wt.detached ? `detached @ ${wt.head || "?"}` : wt.name);
  const suffix = wt.is_main ? "main" : wt.name;
  const running = wt.is_runtime_active ? " · running" : "";
  const head = wt.head ? ` · ${wt.head}` : "";
  return `${branch} (${suffix})${running}${head}`;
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
    <ul className="space-y-px">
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
                style={{ paddingLeft: `${depth * 14 + 6}px` }}
                className={`group flex w-full items-center gap-1 rounded py-[3px] pr-2 text-left text-[12.5px] text-neutral-700 transition hover:bg-neutral-200/60 hover:text-neutral-950 dark:text-neutral-300 dark:hover:bg-neutral-800/70 dark:hover:text-neutral-100 ${
                  isCursor ? "bg-neutral-200/80 ring-1 ring-[#ff9e64]/80 dark:bg-neutral-800" : ""
                }`}
              >
                {isOpen ? (
                  <ChevronDown className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                )}
                {isOpen ? (
                  <FolderOpen className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-neutral-400" />
                ) : (
                  <Folder className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-neutral-400" />
                )}
                <span className="min-w-0 flex-1 truncate">{entry.name}</span>
                {isLoading && <span className="text-[10px] text-neutral-400">…</span>}
                {!isLoading && hasDirtyChild && (
                  <span
                    title="Contains modified files"
                    className="h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500/80"
                  />
                )}
              </button>
              {isOpen && (
                <div className="relative">
                  <span
                    aria-hidden="true"
                    style={{ left: `${depth * 14 + 12}px` }}
                    className="pointer-events-none absolute top-0 bottom-0 w-px bg-neutral-200/80 dark:bg-neutral-800/80"
                  />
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
                </div>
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
              style={{ paddingLeft: `${depth * 14 + 22}px` }}
              title={entry.path}
              className={`flex w-full items-center gap-1.5 rounded py-[3px] pr-2 text-left text-[12.5px] transition ${
                isActive
                  ? "bg-neutral-200/90 font-medium text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
                  : `text-neutral-600 hover:bg-neutral-200/50 hover:text-neutral-950 dark:text-neutral-400 dark:hover:bg-neutral-800/60 dark:hover:text-neutral-100 ${
                      badge ? badge.nameCls : ""
                    }`
              } ${isCursor ? "ring-1 ring-[#ff9e64]" : ""}`}
            >
              <FileCode2
                className={`h-3.5 w-3.5 shrink-0 ${
                  isActive ? "text-neutral-700 dark:text-neutral-200" : "text-neutral-400"
                }`}
              />
              <span className="min-w-0 flex-1 truncate">{entry.name}</span>
              {badge && (
                <span className={`font-mono text-[10.5px] font-semibold ${badge.cls}`}>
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

interface PersistedCodeState {
  repo?: string;
  worktreeByRepo?: Record<string, string>;
  fileByWorktree?: Record<string, string>;
  expandedByWorktree?: Record<string, string[]>;
  sidebarTab?: "files" | "search" | "changes";
  diffBase?: "HEAD" | "tracked";
  viewMode?: "code" | "diff";
}

function codeStateKey(slug: string): string {
  return `dusk.code.state.${slug}`;
}

function loadCodeState(slug: string): PersistedCodeState {
  if (!slug) return {};
  try {
    const raw = window.localStorage.getItem(codeStateKey(slug));
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? (parsed as PersistedCodeState) : {};
  } catch {
    return {};
  }
}

function saveCodeState(slug: string, state: PersistedCodeState): void {
  if (!slug) return;
  try {
    window.localStorage.setItem(codeStateKey(slug), JSON.stringify(state));
  } catch {
    // ignore storage quota errors
  }
}

function worktreeStateKey(repo: string, worktree: string): string {
  return `${repo}::${worktree || "default"}`;
}

export function SourceCodeView() {
  const { slug = "" } = useParams();
  const { theme } = useTheme();
  const { settings, loading: settingsLoading } = useSettings();
  const codeEditor = settings.editor.code_editor || (settings.editor.neovim_enabled ? "neovim" : "codemirror");
  const isNeovimMode = codeEditor === "neovim";

  const { sources, activePane, setActivePane, setActiveCodeContext } = useProjectHistory();

  const savedRef = useRef<PersistedCodeState>(loadCodeState(slug));
  const lastSlugRef = useRef<string>(slug);
  if (lastSlugRef.current !== slug) {
    lastSlugRef.current = slug;
    savedRef.current = loadCodeState(slug);
  }

  const updatePersisted = useCallback(
    (updater: (prev: PersistedCodeState) => PersistedCodeState) => {
      const next = updater(savedRef.current);
      savedRef.current = next;
      saveCodeState(slug, next);
    },
    [slug]
  );

  const repoNames = useMemo(() => Object.keys(sources), [sources]);
  const [selectedRepo, setSelectedRepo] = useState<string>(() => savedRef.current.repo || "");
  const [worktreesByRepo, setWorktreesByRepo] = useState<Record<string, WorktreeInfo[]>>({});
  const [worktreeDefaults, setWorktreeDefaults] = useState<Record<string, WorktreeDefaultInfo>>({});
  const [selectedWorktree, setSelectedWorktree] = useState<string>("");

  // VS Code-style sidebar tabs (Explorer active by default, restored from last session)
  const [sidebarTab, setSidebarTab] = useState<"files" | "search" | "changes">(
    () => savedRef.current.sidebarTab || "files"
  );
  const [diffBase, setDiffBase] = useState<"HEAD" | "tracked">(
    () => savedRef.current.diffBase || "HEAD"
  );

  const [changesData, setChangesData] = useState<RepoChangesData | null>(null);
  const [entriesByDir, setEntriesByDir] = useState<Record<string, RepoTreeEntry[]>>({});
  const [expandedDirs, setExpandedDirs] = useState<Set<string>>(() => new Set());
  const [loadingDirs, setLoadingDirs] = useState<Set<string>>(() => new Set());

  const [fileFilter, setFileFilter] = useState("");
  const [searchResults, setSearchResults] = useState<RepoFileMatch[] | null>(null);

  const [activePath, setActivePath] = useState<string | null>(null);
  const [cursorPath, setCursorPath] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<"code" | "diff">(
    () => savedRef.current.viewMode || "code"
  );
  const [sideBySide, setSideBySide] = useState(true);
  const [wordWrap, setWordWrap] = useState(false);

  const [fileData, setFileData] = useState<RepoFileData | null>(null);
  const [diffData, setDiffData] = useState<RepoDiffData | null>(null);
  const [viewerError, setViewerError] = useState<string | null>(null);
  const [loadingViewer, setLoadingViewer] = useState(false);
  const [copiedPath, setCopiedPath] = useState(false);

  // Full-screen embedded Neovim state (used when codeEditor === "neovim")
  const [nvimSession, setNvimSession] = useState<TerminalSessionInfo | null>(null);
  const [nvimLoading, setNvimLoading] = useState(false);
  const [nvimError, setNvimError] = useState<string | null>(null);
  const [nvimExited, setNvimExited] = useState(false);

  const viewerHandleRef = useRef<CodeViewerHandle | null>(null);
  const xtermHandleRef = useRef<XtermHandle | null>(null);
  const filterInputRef = useRef<HTMLInputElement | null>(null);
  const explorerListRef = useRef<HTMLDivElement | null>(null);

  const [repoTick, setRepoTick] = useState(0);
  const triggerRefresh = useCallback(() => setRepoTick((t) => t + 1), []);

  const chooseRepo = useCallback(
    (repo: string) => {
      setSelectedRepo(repo);
      if (repo) {
        updatePersisted((prev) => ({ ...prev, repo }));
      }
    },
    [updatePersisted]
  );

  const chooseWorktree = useCallback(
    (repo: string, wtPath: string) => {
      setSelectedWorktree(wtPath);
      if (repo && wtPath) {
        updatePersisted((prev) => ({
          ...prev,
          repo,
          worktreeByRepo: { ...(prev.worktreeByRepo || {}), [repo]: wtPath },
        }));
      }
    },
    [updatePersisted]
  );

  // Restore last opened repo for this project, or fall back to first available repo
  useEffect(() => {
    if (repoNames.length === 0) {
      setSelectedRepo("");
      return;
    }
    const remembered = savedRef.current.repo;
    if (selectedRepo && repoNames.includes(selectedRepo)) return;
    if (remembered && repoNames.includes(remembered)) {
      setSelectedRepo(remembered);
    } else {
      setSelectedRepo(repoNames[0]);
    }
  }, [repoNames, selectedRepo]);

  // Discover all git worktrees + runtime/branch defaults for project repositories
  useEffect(() => {
    if (!slug) return;
    let active = true;
    api
      .projectWorktrees(slug)
      .then((res) => {
        if (!active) return;
        setWorktreesByRepo(res.repos || {});
        setWorktreeDefaults(res.defaults || {});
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

  // Restore explicitly chosen worktree for this repo, else default to runtime-running (or repo branch)
  useEffect(() => {
    if (!selectedRepo || repoWorktrees.length === 0) {
      setSelectedWorktree("");
      return;
    }
    if (selectedWorktree && repoWorktrees.some((w) => w.path === selectedWorktree)) {
      return;
    }
    const savedWt = savedRef.current.worktreeByRepo?.[selectedRepo];
    if (savedWt && repoWorktrees.some((w) => w.path === savedWt)) {
      setSelectedWorktree(savedWt);
      return;
    }
    const preferred =
      worktreeDefaults[selectedRepo]?.path ||
      repoWorktrees.find((w) => w.is_default)?.path ||
      repoWorktrees[0].path;
    setSelectedWorktree(preferred);
  }, [selectedRepo, repoWorktrees, worktreeDefaults, selectedWorktree]);

  const selectedWorktreeInfo = useMemo(
    () => repoWorktrees.find((w) => w.path === selectedWorktree) || null,
    [repoWorktrees, selectedWorktree]
  );

  const activeWorktreeParam = selectedWorktree || undefined;

  // Persist sidebarTab, diffBase, and viewMode changes
  useEffect(() => {
    updatePersisted((prev) => ({
      ...prev,
      sidebarTab,
      diffBase,
      viewMode,
    }));
  }, [sidebarTab, diffBase, viewMode, updatePersisted]);

  // Restore per-(repo, worktree) open file & expanded folders when switching repo/worktree
  useEffect(() => {
    setEntriesByDir({});
    setFileData(null);
    setDiffData(null);
    setViewerError(null);
    setFileFilter("");
    setSearchResults(null);
    setNvimSession(null);
    setNvimError(null);
    setNvimExited(false);

    if (!selectedRepo) {
      setExpandedDirs(new Set());
      setActivePath(null);
      return;
    }
    const wtKey = worktreeStateKey(selectedRepo, selectedWorktree);
    const restoredFile = savedRef.current.fileByWorktree?.[wtKey] || null;
    const restoredExpanded = savedRef.current.expandedByWorktree?.[wtKey] || [];
    setActivePath(restoredFile);
    setCursorPath(restoredFile);
    setExpandedDirs(new Set(restoredExpanded));
  }, [slug, selectedRepo, selectedWorktree]);

  // Persist active open file & expanded folders for the current (repo, worktree)
  useEffect(() => {
    if (!selectedRepo || (repoWorktrees.length > 0 && !selectedWorktree)) return;
    const wtKey = worktreeStateKey(selectedRepo, selectedWorktree);
    updatePersisted((prev) => {
      const nextFiles = { ...(prev.fileByWorktree || {}) };
      if (activePath) nextFiles[wtKey] = activePath;
      else delete nextFiles[wtKey];

      const nextExpanded = { ...(prev.expandedByWorktree || {}) };
      const dirList = Array.from(expandedDirs);
      if (dirList.length > 0) nextExpanded[wtKey] = dirList;
      else delete nextExpanded[wtKey];

      return {
        ...prev,
        repo: selectedRepo,
        fileByWorktree: nextFiles,
        expandedByWorktree: nextExpanded,
      };
    });
  }, [selectedRepo, selectedWorktree, repoWorktrees.length, activePath, expandedDirs, updatePersisted]);

  // --- Full-screen Neovim launcher (when codeEditor === "neovim") ----------
  const launchNeovim = useCallback(async () => {
    if (!slug || !selectedRepo || !isNeovimMode) return;
    setNvimLoading(true);
    setNvimError(null);
    setActivePane("main");
    try {
      const res = await api.openNeovimEditor(slug, {
        repo: selectedRepo,
        worktree: activeWorktreeParam,
      });
      setNvimSession(res.session);
      setNvimExited(!res.session.alive);
      window.setTimeout(() => xtermHandleRef.current?.focus(), 40);
    } catch (err) {
      setNvimError(err instanceof Error ? err.message : "Failed to start Neovim");
    } finally {
      setNvimLoading(false);
    }
  }, [slug, selectedRepo, isNeovimMode, activeWorktreeParam, setActivePane]);

  const closeAndRestartNeovim = useCallback(async () => {
    const current = nvimSession;
    setNvimSession(null);
    setNvimExited(false);
    setNvimError(null);
    if (current && slug) {
      try {
        await api.closeNeovimEditor(slug, current.id);
      } catch {
        // ignore
      }
    }
    void launchNeovim();
  }, [nvimSession, slug, launchNeovim]);

  // Auto-open Neovim immediately when in Neovim mode and worktree is resolved
  useEffect(() => {
    if (settingsLoading || !isNeovimMode || !slug || !selectedRepo) return;
    // Wait until worktree list has populated if repo has worktrees so we launch in the runtime-default worktree
    if (repoWorktrees.length > 0 && !selectedWorktree) return;
    let active = true;
    setNvimLoading(true);
    setNvimError(null);
    setActivePane("main");
    api
      .openNeovimEditor(slug, {
        repo: selectedRepo,
        worktree: activeWorktreeParam,
      })
      .then((res) => {
        if (!active) return;
        setNvimSession(res.session);
        setNvimExited(!res.session.alive);
        window.setTimeout(() => xtermHandleRef.current?.focus(), 40);
      })
      .catch((err: Error) => {
        if (active) setNvimError(err.message);
      })
      .finally(() => {
        if (active) setNvimLoading(false);
      });
    return () => {
      active = false;
    };
  }, [
    settingsLoading,
    isNeovimMode,
    slug,
    selectedRepo,
    selectedWorktree,
    repoWorktrees.length,
    activeWorktreeParam,
    setActivePane,
  ]);

  // --- CodeMirror Explorer / Watcher / File & Diff Loading -----------------
  useEffect(() => {
    if (isNeovimMode || !slug || !selectedRepo) return;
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
  }, [isNeovimMode, slug, selectedRepo, activeWorktreeParam, triggerRefresh]);

  // Load git changes + root directory listing (CodeMirror mode only)
  useEffect(() => {
    if (isNeovimMode || !slug || !selectedRepo) return;
    let active = true;

    Promise.all([
      api.sourceChanges(slug, selectedRepo, diffBase, activeWorktreeParam),
      api.sourceTree(slug, selectedRepo, "", activeWorktreeParam),
    ])
      .then(([changesRes, rootTree]) => {
        if (!active) return;
        setChangesData(changesRes);
        setEntriesByDir((prev) => ({ ...prev, "": rootTree.entries }));
        // On initial open, stay in Explorer + normal File view with git gutter highlights
        setActivePath((current) => {
          if (current) return current;
          if (changesRes.changes.length > 0) {
            const firstNonDeleted =
              changesRes.changes.find((c) => c.status !== "D") || changesRes.changes[0];
            setViewMode(firstNonDeleted.status === "D" ? "diff" : "code");
            return firstNonDeleted.path;
          }
          return null;
        });
      })
      .catch((err: Error) => {
        if (active) setViewerError(err.message);
      });

    return () => {
      active = false;
    };
  }, [isNeovimMode, slug, selectedRepo, activeWorktreeParam, diffBase, repoTick]);

  // Load/refresh currently expanded directories (including restored folders on mount)
  useEffect(() => {
    if (isNeovimMode || !slug || !selectedRepo || expandedDirs.size === 0) return;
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
  }, [isNeovimMode, slug, selectedRepo, activeWorktreeParam, repoTick, expandedDirs]);

  // Search files when Search tab is active
  useEffect(() => {
    if (isNeovimMode || !slug || !selectedRepo) return;
    const q = fileFilter.trim();
    if (!q && sidebarTab !== "search") {
      setSearchResults(null);
      return;
    }
    let active = true;
    const timer = window.setTimeout(() => {
      api
        .sourceFiles(slug, selectedRepo, q, 120, activeWorktreeParam)
        .then((res) => {
          if (active) setSearchResults(res.files);
        })
        .catch(() => {
          if (active) setSearchResults([]);
        });
    }, 120);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [isNeovimMode, slug, selectedRepo, activeWorktreeParam, fileFilter, sidebarTab, repoTick]);

  // Load selected file (with git line-change markers) or diff content
  useEffect(() => {
    if (isNeovimMode || !slug || !selectedRepo || !activePath) {
      if (!activePath) {
        setFileData(null);
        setDiffData(null);
      }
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
        .sourceFile(slug, selectedRepo, activePath, activeWorktreeParam, diffBase)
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
  }, [isNeovimMode, slug, selectedRepo, activeWorktreeParam, activePath, viewMode, diffBase, repoTick]);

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
    if (isNeovimMode || activePane !== "sidebar" || !cursorPath || !explorerListRef.current) return;
    const el = explorerListRef.current.querySelector<HTMLElement>(
      `[data-code-item="${CSS.escape(cursorPath)}"]`
    );
    el?.scrollIntoView({ block: "nearest" });
  }, [isNeovimMode, activePane, cursorPath]);

  // Subscribe to Dusk keyboard commands for Source Code view
  useEffect(() => {
    return subscribeDuskCommands((cmd) => {
      if (cmd.type === "code:select-worktree") {
        chooseRepo(cmd.repo);
        chooseWorktree(cmd.repo, cmd.worktree);
        return;
      }
      if (cmd.type === "code:select-repo") {
        chooseRepo(cmd.repo);
        return;
      }

      if (isNeovimMode) return;

      if (cmd.type === "code:toggle-diff-layout") {
        setSideBySide((s) => !s);
        return;
      }
      if (cmd.type === "code:diff-nav") {
        viewerHandleRef.current?.goToDiff(cmd.dir);
        return;
      }
      if (cmd.type === "mode:code" && cmd.tab) {
        setSidebarTab(cmd.tab);
        setActivePane("sidebar");
        return;
      }
      if (cmd.type === "nav:search") {
        setSidebarTab("search");
        setActivePane("sidebar");
        window.setTimeout(() => filterInputRef.current?.focus(), 20);
        return;
      }

      // Main pane scrolling via CodeMirror handle
      if (activePane === "main") {
        if (cmd.type === "scroll:lines") {
          viewerHandleRef.current?.scrollLines(cmd.delta);
          return;
        }
        if (cmd.type === "scroll:half-page") {
          viewerHandleRef.current?.scrollHalfPage(cmd.dir);
          return;
        }
        if (cmd.type === "scroll:edge") {
          if (cmd.edge === "top") viewerHandleRef.current?.scrollToTop();
          else viewerHandleRef.current?.scrollToBottom();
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

        if (sidebarTab === "search") {
          const list = searchResults || [];
          if (list.length === 0) return;
          const idx = Math.max(
            0,
            list.findIndex((m) => m.path === (cursorPath || activePath))
          );
          if (cmd.type === "tree:move") {
            const next = Math.max(0, Math.min(list.length - 1, idx + cmd.delta));
            setCursorPath(list[next].path);
          } else if (cmd.type === "scroll:edge") {
            const next = cmd.edge === "top" ? 0 : list.length - 1;
            setCursorPath(list[next].path);
          } else if (cmd.type === "tree:open") {
            const item = list[idx];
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
    isNeovimMode,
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
    chooseRepo,
    chooseWorktree,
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
          Link a local git repository to this project to browse source files or open Neovim here.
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

  // =========================================================================
  // FULL-SCREEN NEOVIM MODE (no side panel, no git diff sidebar)
  // =========================================================================
  if (isNeovimMode) {
    return (
      <div
        onMouseDownCapture={() => setActivePane("main")}
        className={`flex min-h-0 flex-1 flex-col overflow-hidden bg-white dark:bg-[#0a0a0a] ${
          activePane === "main" ? "shadow-[inset_0_2px_0_0_#ff9e64]" : ""
        }`}
      >
        {/* Minimal repo + worktree + Neovim bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-200 bg-neutral-50/70 px-3 py-1.5 dark:border-neutral-800 dark:bg-neutral-950">
          <div className="flex min-w-0 items-center gap-2">
            <div className="flex items-center gap-1.5">
              <FolderGit2 className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
              <select
                value={selectedRepo}
                onChange={(e) => chooseRepo(e.target.value)}
                aria-label="Select source repository"
                className="rounded-md border border-neutral-200 bg-white px-2 py-1 text-xs font-medium text-neutral-900 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-100"
              >
                {repoNames.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            </div>

            {repoWorktrees.length > 0 && (
              <div className="flex min-w-0 items-center gap-1.5">
                <GitBranch className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                {selectedWorktreeInfo?.is_runtime_active && (
                  <span
                    title="Currently running in local runtime"
                    className="h-2 w-2 shrink-0 rounded-full bg-emerald-500"
                  />
                )}
                <select
                  value={selectedWorktree}
                  onChange={(e) => chooseWorktree(selectedRepo, e.target.value)}
                  aria-label="Select git worktree"
                  title={selectedWorktree || undefined}
                  className="max-w-[320px] truncate rounded-md border border-neutral-200 bg-white px-2 py-1 font-mono text-[11px] text-neutral-700 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300"
                >
                  {repoWorktrees.map((wt) => (
                    <option key={wt.path} value={wt.path}>
                      {formatWorktreeLabel(wt)}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <button
              type="button"
              onClick={triggerRefresh}
              title="Refresh worktrees"
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="flex items-center gap-2">
            {nvimSession && (
              <span className="inline-flex items-center gap-1.5 rounded border border-neutral-200 px-2 py-0.5 font-mono text-[10.5px] text-neutral-500 dark:border-neutral-800 dark:text-neutral-400">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    nvimExited ? "bg-neutral-400" : "bg-emerald-500"
                  }`}
                />
                <Terminal className="h-3 w-3" />
                <span>{nvimExited ? "Exited" : "Neovim"}</span>
              </span>
            )}
            {nvimExited ? (
              <button
                type="button"
                onClick={() => void launchNeovim()}
                title="Restart Neovim"
                className="inline-flex items-center gap-1 rounded-md border border-neutral-200 bg-white px-2 py-1 text-[11px] font-medium text-neutral-700 transition hover:border-neutral-300 hover:text-neutral-950 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:border-neutral-700"
              >
                <RotateCw className="h-3 w-3" />
                <span>Restart</span>
              </button>
            ) : (
              nvimSession && (
                <button
                  type="button"
                  onClick={() => void closeAndRestartNeovim()}
                  title="Restart Neovim session"
                  className="inline-flex h-6 w-6 items-center justify-center rounded-md border border-neutral-200 bg-white text-neutral-500 transition hover:border-neutral-300 hover:text-neutral-900 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-400 dark:hover:border-neutral-700 dark:hover:text-neutral-100"
                >
                  <RotateCw className="h-3 w-3" />
                </button>
              )
            )}
            <Link
              to="/settings"
              title="Editor settings"
              className="inline-flex h-6 w-6 items-center justify-center rounded-md text-neutral-400 transition hover:bg-neutral-200/70 hover:text-neutral-800 dark:hover:bg-neutral-800 dark:hover:text-neutral-200"
            >
              <Settings className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>

        {/* Full-viewport Neovim PTY */}
        <div className="relative min-h-0 flex-1">
          {nvimError ? (
            <div className="m-6 max-w-lg rounded-lg border border-rose-200 bg-rose-50 p-4 text-xs text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
              <p className="font-medium">Could not start embedded Neovim</p>
              <p className="mt-1 font-mono text-[11px]">{nvimError}</p>
              <div className="mt-3 flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => void launchNeovim()}
                  className="rounded-md bg-neutral-900 px-2.5 py-1 text-xs font-medium text-white dark:bg-neutral-100 dark:text-neutral-950"
                >
                  Retry
                </button>
                <Link
                  to="/settings"
                  className="inline-flex items-center gap-1 rounded-md border border-neutral-300 bg-white px-2.5 py-1 text-xs font-medium text-neutral-700 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200"
                >
                  <Settings className="h-3.5 w-3.5" />
                  <span>Open Settings</span>
                </Link>
              </div>
            </div>
          ) : nvimSession ? (
            <Suspense
              fallback={
                <div className="flex h-full items-center justify-center text-xs text-neutral-400">
                  Loading Neovim…
                </div>
              }
            >
              <XtermPane
                key={nvimSession.id}
                slug={slug}
                sessionId={nvimSession.id}
                theme={theme}
                onExit={() => setNvimExited(true)}
                onReady={(h) => {
                  xtermHandleRef.current = h;
                }}
              />
            </Suspense>
          ) : (
            <div className="flex h-full items-center justify-center text-xs text-neutral-400">
              {nvimLoading ? "Starting Neovim…" : "Preparing Neovim…"}
            </div>
          )}
        </div>
      </div>
    );
  }

  // =========================================================================
  // CODEMIRROR MODE (VS Code-style sidebar + normal file view with git gutter)
  // =========================================================================
  const changeCount = changesData?.changes.length || 0;
  const activeLanguage =
    (viewMode === "diff" ? diffData?.language : fileData?.language) || "plaintext";
  const isBinary = viewMode === "diff" ? Boolean(diffData?.binary) : Boolean(fileData?.binary);
  const lineChanges = fileData?.line_changes;
  const changedLineCount =
    (lineChanges?.added.length || 0) +
    (lineChanges?.modified.length || 0) +
    (lineChanges?.deleted.length || 0);

  return (
    <div className="flex min-h-0 flex-1 overflow-hidden">
      {/* VS Code-style Side Panel */}
      <div
        ref={explorerListRef}
        onMouseDownCapture={() => setActivePane("sidebar")}
        className={`flex w-72 shrink-0 flex-col bg-neutral-50/50 dark:bg-[#0d0d0d] ${
          activePane === "sidebar"
            ? "border-r-2 border-r-[#ff9e64] shadow-[inset_0_2px_0_0_#ff9e64]"
            : "border-r border-neutral-200 dark:border-neutral-800"
        }`}
      >
        {/* VS Code Activity Tabs: Explorer | Search | Source Control */}
        <div className="flex items-center justify-between border-b border-neutral-200/80 px-2 py-1.5 dark:border-neutral-800/80">
          <div className="flex items-center gap-0.5">
            <button
              type="button"
              onClick={() => setSidebarTab("files")}
              title="Explorer"
              className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-[11.5px] font-medium transition ${
                sidebarTab === "files"
                  ? "bg-neutral-200/80 text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
                  : "text-neutral-500 hover:bg-neutral-200/40 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800/50 dark:hover:text-neutral-100"
              }`}
            >
              <Files className="h-3.5 w-3.5" />
              <span>Explorer</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setSidebarTab("search");
                window.setTimeout(() => filterInputRef.current?.focus(), 20);
              }}
              title="Search files (/)"
              className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11.5px] font-medium transition ${
                sidebarTab === "search"
                  ? "bg-neutral-200/80 text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
                  : "text-neutral-500 hover:bg-neutral-200/40 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800/50 dark:hover:text-neutral-100"
              }`}
            >
              <Search className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setSidebarTab("changes")}
              title="Source Control (Space g s)"
              className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11.5px] font-medium transition ${
                sidebarTab === "changes"
                  ? "bg-neutral-200/80 text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
                  : "text-neutral-500 hover:bg-neutral-200/40 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800/50 dark:hover:text-neutral-100"
              }`}
            >
              <GitBranch className="h-3.5 w-3.5" />
              {changeCount > 0 && (
                <span className="rounded-full bg-sky-500/15 px-1.5 py-0.2 font-mono text-[10px] font-semibold text-sky-700 dark:text-sky-300">
                  {changeCount}
                </span>
              )}
            </button>
          </div>

          <button
            type="button"
            onClick={triggerRefresh}
            title="Refresh repository state"
            className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded text-neutral-400 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
        </div>

        {/* Workspace repo + worktree/branch selector */}
        <div className="space-y-1.5 border-b border-neutral-200/80 px-2.5 py-2 dark:border-neutral-800/80">
          <div className="flex items-center gap-1.5">
            <FolderGit2 className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
            <select
              value={selectedRepo}
              onChange={(e) => chooseRepo(e.target.value)}
              aria-label="Select source repository"
              className="min-w-0 flex-1 rounded border border-neutral-200 bg-white px-2 py-1 text-xs font-medium text-neutral-900 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-100"
            >
              {repoNames.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
          </div>

          {repoWorktrees.length > 0 && (
            <div className="flex items-center gap-1.5">
              {selectedWorktreeInfo?.is_runtime_active ? (
                <span
                  title="Currently running in local runtime"
                  className="ml-0.5 h-2.5 w-2.5 shrink-0 rounded-full bg-emerald-500"
                />
              ) : (
                <GitBranch className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
              )}
              <select
                value={selectedWorktree}
                onChange={(e) => chooseWorktree(selectedRepo, e.target.value)}
                aria-label="Select git worktree"
                title={selectedWorktree || undefined}
                className="min-w-0 flex-1 rounded border border-neutral-200 bg-white px-2 py-1 font-mono text-[11px] text-neutral-700 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300"
              >
                {repoWorktrees.map((wt) => (
                  <option key={wt.path} value={wt.path}>
                    {formatWorktreeLabel(wt)}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        {/* Panel Body: Explorer | Search | Source Control */}
        {sidebarTab === "files" && (
          <div className="flex min-h-0 flex-1 flex-col">
            <div className="flex items-center justify-between px-3 pt-2 pb-1">
              <span className="truncate text-[10.5px] font-semibold tracking-wider text-neutral-500 uppercase dark:text-neutral-400">
                {selectedRepo}
              </span>
              {expandedDirs.size > 0 && (
                <button
                  type="button"
                  onClick={() => setExpandedDirs(new Set())}
                  title="Collapse all folders"
                  className="inline-flex h-5 w-5 items-center justify-center rounded text-neutral-400 transition hover:bg-neutral-200/70 hover:text-neutral-800 dark:hover:bg-neutral-800 dark:hover:text-neutral-200"
                >
                  <ChevronsDownUp className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
            <div className="flex-1 overflow-y-auto px-1.5 pb-3">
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
            </div>
          </div>
        )}

        {sidebarTab === "search" && (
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
                  placeholder="Find files by name or path…"
                  className="w-full rounded border border-neutral-200 bg-white py-1 pr-7 pl-8 text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-100 dark:placeholder:text-neutral-500"
                />
                {fileFilter && (
                  <button
                    type="button"
                    onClick={() => setFileFilter("")}
                    aria-label="Clear filter"
                    className="absolute top-1/2 right-2 -translate-y-1/2 text-neutral-400 hover:text-neutral-700 dark:hover:text-neutral-200"
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
            </div>
            <div className="flex-1 overflow-y-auto p-1.5">
              {!searchResults || searchResults.length === 0 ? (
                <p className="px-2 py-6 text-center text-xs text-neutral-400">
                  {fileFilter.trim() ? "No matching files" : "Type to filter repository files"}
                </p>
              ) : (
                <ul className="space-y-px">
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
                          className={`flex w-full items-center gap-1.5 rounded px-2 py-1 text-left transition ${
                            isActive
                              ? "bg-neutral-200/90 text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
                              : "text-neutral-700 hover:bg-neutral-200/50 dark:text-neutral-300 dark:hover:bg-neutral-800/60"
                          } ${isCursor ? "ring-1 ring-[#ff9e64]" : ""}`}
                        >
                          <FileCode2 className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                          <div className="min-w-0 flex-1">
                            <div
                              className={`truncate text-xs font-medium ${
                                !isActive && badge ? badge.nameCls : ""
                              }`}
                            >
                              {match.name}
                            </div>
                            {dir && (
                              <div className="truncate font-mono text-[10px] text-neutral-400">
                                {dir}
                              </div>
                            )}
                          </div>
                          {badge && (
                            <span className={`font-mono text-[10px] font-semibold ${badge.cls}`}>
                              {badge.label}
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
        )}

        {sidebarTab === "changes" && (
          <div className="flex min-h-0 flex-1 flex-col">
            {changesData?.is_git_repo && (
              <div className="flex items-center justify-between gap-2 border-b border-neutral-200/70 px-2.5 py-2 text-[11px] dark:border-neutral-800/70">
                <div className="inline-flex items-center gap-0.5 rounded border border-neutral-200 bg-white p-0.5 dark:border-neutral-800 dark:bg-neutral-900">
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

            <div className="flex-1 overflow-y-auto px-1.5 py-2">
              {!changesData?.is_git_repo ? (
                <p className="px-2 py-6 text-center text-xs text-neutral-400">
                  Not a git repository. Use <strong>Explorer</strong> to browse files.
                </p>
              ) : changeCount === 0 ? (
                <div className="px-3 py-8 text-center">
                  <p className="text-xs font-medium text-neutral-700 dark:text-neutral-300">
                    Working tree clean
                  </p>
                  <p className="mt-1 text-[11px] leading-relaxed text-neutral-400">
                    No changes compared to <code className="font-mono">{changesData.base_label}</code>.
                  </p>
                </div>
              ) : (
                <>
                  <div className="mb-1 px-2 text-[10.5px] font-semibold tracking-wider text-neutral-500 uppercase dark:text-neutral-400">
                    Changes ({changeCount})
                  </div>
                  <ul className="space-y-px">
                    {changesData.changes.map((item) => {
                      const isActive = activePath === item.path;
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
                            className={`flex w-full items-center gap-1.5 rounded px-2 py-1 text-left transition ${
                              isActive
                                ? "bg-neutral-200/90 text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
                                : "text-neutral-700 hover:bg-neutral-200/50 dark:text-neutral-300 dark:hover:bg-neutral-800/60"
                            } ${isCursor ? "ring-1 ring-[#ff9e64]" : ""}`}
                          >
                            <FileCode2 className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                            <div className="min-w-0 flex-1">
                              <div className="truncate text-xs font-medium">
                                {fileName(item.path)}
                              </div>
                              {dir && (
                                <div className="truncate font-mono text-[10px] text-neutral-400">
                                  {dir}
                                </div>
                              )}
                            </div>
                            {(item.additions > 0 || item.deletions > 0) && (
                              <span className="shrink-0 font-mono text-[10px]">
                                {item.additions > 0 && (
                                  <span className="text-emerald-600 dark:text-emerald-400">
                                    +{item.additions}
                                  </span>
                                )}
                                {item.deletions > 0 && (
                                  <span className="ml-1 text-rose-600 dark:text-rose-400">
                                    -{item.deletions}
                                  </span>
                                )}
                              </span>
                            )}
                            <span
                              className={`w-3 shrink-0 text-right font-mono text-[10.5px] font-semibold ${badge.cls}`}
                            >
                              {badge.label}
                            </span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                </>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Main CodeMirror File / Diff Viewport */}
      <div
        onMouseDownCapture={() => setActivePane("main")}
        className={`flex min-w-0 flex-1 flex-col bg-white dark:bg-[#0a0a0a] ${
          activePane === "main" ? "shadow-[inset_0_2px_0_0_#ff9e64]" : ""
        }`}
      >
        {activePath ? (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-200 bg-neutral-50/70 px-4 py-1.5 dark:border-neutral-800 dark:bg-neutral-950">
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
                {viewMode === "code" && changedLineCount > 0 && (
                  <span
                    title={`Changed lines highlighted in gutter vs ${lineChanges?.base_label || diffBase} (]c / [c to jump)`}
                    className="hidden items-center gap-1 rounded border border-neutral-200 bg-white px-1.5 py-0.5 font-mono text-[10px] text-neutral-500 sm:inline-flex dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-400"
                  >
                    {(lineChanges?.added.length || 0) > 0 && (
                      <span className="text-emerald-600 dark:text-emerald-400">
                        +{lineChanges?.added.length}
                      </span>
                    )}
                    {(lineChanges?.modified.length || 0) > 0 && (
                      <span className="text-sky-600 dark:text-sky-400">
                        ~{lineChanges?.modified.length}
                      </span>
                    )}
                    {(lineChanges?.deleted.length || 0) > 0 && (
                      <span className="text-rose-600 dark:text-rose-400">
                        -{lineChanges?.deleted.length}
                      </span>
                    )}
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
                        Loading editor…
                      </div>
                    }
                  >
                    <CodeMirrorViewer
                      key={`${selectedRepo}:${selectedWorktree}:${viewMode}:${activePath}`}
                      mode={viewMode}
                      language={activeLanguage}
                      filePath={activePath}
                      theme={theme}
                      code={fileData?.content || ""}
                      original={diffData?.original || ""}
                      modified={diffData?.modified || ""}
                      lineChanges={fileData?.line_changes}
                      sideBySide={sideBySide}
                      wordWrap={wordWrap}
                      onReady={(h) => {
                        viewerHandleRef.current = h;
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
              Select a file from Explorer
            </p>
            <p className="mt-1 max-w-xs text-xs text-neutral-400">
              Browse files in <span className="font-mono">{selectedRepo}</span> or press{" "}
              <kbd className="rounded border border-neutral-200 px-1 py-0.5 font-mono text-[10px] dark:border-neutral-700">
                Space f f
              </kbd>{" "}
              to fuzzy-open a file. Git-changed lines highlight automatically on the line-number bar.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
