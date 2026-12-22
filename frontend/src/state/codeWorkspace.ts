import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  api,
  type RepoChangeItem,
  type RepoChangesData,
  type RepoFileMatch,
  type RepoTreeEntry,
  type WorktreeDefaultInfo,
  type WorktreeInfo,
} from "../api";
import { subscribeDuskCommands } from "../keybindings";

export type CodePanelTab = "files" | "changes";
export type DiffBase = "HEAD" | "tracked";
export type CodeViewMode = "code" | "diff";

interface PersistedCodeState {
  repo?: string;
  worktreeByRepo?: Record<string, string>;
  fileByWorktree?: Record<string, string>;
  expandedByWorktree?: Record<string, string[]>;
  sidebarTab?: string;
  diffBase?: DiffBase;
  viewMode?: CodeViewMode;
}

/** Remembered files and folders are kept for this many worktrees, most recent first. */
const MAX_REMEMBERED_WORKTREES = 50;
const SAVE_DELAY_MS = 400;

/** Code mode state saved by earlier versions in this browser, used once to seed the server. */
function loadLegacyCodeState(slug: string): PersistedCodeState {
  if (!slug) return {};
  try {
    const raw = window.localStorage.getItem(`dusk.code.state.${slug}`);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? (parsed as PersistedCodeState) : {};
  } catch {
    return {};
  }
}

/** Keep only the most recently used worktrees' entries, with `key` as the newest. */
function touchEntry<T>(
  map: Record<string, T> | undefined,
  key: string,
  value: T | undefined
): Record<string, T> {
  const next = { ...(map || {}) };
  delete next[key];
  if (value !== undefined) next[key] = value;
  const keys = Object.keys(next);
  for (const old of keys.slice(0, Math.max(0, keys.length - MAX_REMEMBERED_WORKTREES))) {
    delete next[old];
  }
  return next;
}

function worktreeStateKey(repo: string, worktree: string): string {
  return `${repo}::${worktree || "default"}`;
}

function toPanelTab(raw: string | undefined): CodePanelTab {
  return raw === "changes" ? "changes" : "files";
}

interface CodeWorkspaceOptions {
  slug: string;
  sources: Record<string, string>;
  /** Fetch and watch the repository only while the Code panel is in use. */
  enabled: boolean;
  isNeovimMode: boolean;
  /** Called when a file is opened, so the shell can bring the Code page forward. */
  onOpenFile: () => void;
}

/**
 * Repository, worktree, explorer and selection state for Code mode.
 *
 * Lives in the project shell rather than the Code page so the side panel keeps its
 * files while Dashboard, Sources and other shared pages are open.
 */
export function useCodeWorkspaceState({
  slug,
  sources,
  enabled,
  isNeovimMode,
  onOpenFile,
}: CodeWorkspaceOptions) {
  // Saved state comes from the server. Until it has loaded for this project nothing is
  // selected and nothing is saved, so defaults never overwrite what was stored.
  const savedRef = useRef<PersistedCodeState>({});
  const savedSlugRef = useRef<string | null>(null);
  if (savedSlugRef.current !== slug) {
    savedSlugRef.current = slug;
    savedRef.current = {};
  }
  const [stateSlug, setStateSlug] = useState<string | null>(null);
  const stateLoaded = stateSlug === slug;
  const stateSlugRef = useRef<string | null>(null);
  stateSlugRef.current = stateSlug;

  const pendingSaveRef = useRef<{ slug: string; state: PersistedCodeState } | null>(null);
  const saveTimerRef = useRef<number | undefined>(undefined);
  const flushSave = useCallback((keepalive = false) => {
    window.clearTimeout(saveTimerRef.current);
    const pending = pendingSaveRef.current;
    if (!pending) return;
    pendingSaveRef.current = null;
    api.saveProjectUiState(pending.slug, "code", pending.state, keepalive).catch(() => {
      // the next change saves again
    });
  }, []);

  const updatePersisted = useCallback(
    (patch: (prev: PersistedCodeState) => PersistedCodeState) => {
      if (stateSlugRef.current !== slug) return;
      const next = patch(savedRef.current);
      savedRef.current = next;
      pendingSaveRef.current = { slug, state: next };
      window.clearTimeout(saveTimerRef.current);
      saveTimerRef.current = window.setTimeout(() => flushSave(), SAVE_DELAY_MS);
    },
    [slug, flushSave]
  );

  // Send a pending save when the tab is hidden or closed, and before switching project.
  useEffect(() => {
    const onHidden = () => {
      if (document.visibilityState === "hidden") flushSave(true);
    };
    const onPageHide = () => flushSave(true);
    document.addEventListener("visibilitychange", onHidden);
    window.addEventListener("pagehide", onPageHide);
    return () => {
      document.removeEventListener("visibilitychange", onHidden);
      window.removeEventListener("pagehide", onPageHide);
      flushSave(true);
    };
  }, [slug, flushSave]);

  const repoNames = useMemo(() => Object.keys(sources), [sources]);
  const [selectedRepo, setSelectedRepo] = useState("");
  const [selectedWorktree, setSelectedWorktree] = useState("");
  const [worktreesByRepo, setWorktreesByRepo] = useState<Record<string, WorktreeInfo[]>>({});
  const [worktreeDefaults, setWorktreeDefaults] = useState<Record<string, WorktreeDefaultInfo>>({});
  const [worktreesLoaded, setWorktreesLoaded] = useState(false);

  const [tab, setTab] = useState<CodePanelTab>("files");
  const [diffBase, setDiffBase] = useState<DiffBase>("HEAD");
  const [viewMode, setViewMode] = useState<CodeViewMode>("code");

  const [changesData, setChangesData] = useState<RepoChangesData | null>(null);
  const [entriesByDir, setEntriesByDir] = useState<Record<string, RepoTreeEntry[]>>({});
  const [expandedDirs, setExpandedDirs] = useState<Set<string>>(() => new Set());
  const [loadingDirs, setLoadingDirs] = useState<Set<string>>(() => new Set());
  const [filter, setFilter] = useState("");
  const [searchResults, setSearchResults] = useState<RepoFileMatch[] | null>(null);
  const [activePath, setActivePath] = useState<string | null>(null);
  const [cursorPath, setCursorPath] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [repoTick, setRepoTick] = useState(0);
  const refresh = useCallback(() => setRepoTick((t) => t + 1), []);

  // Path waiting to be opened in Neovim. The Code page consumes it once a session is ready.
  const pendingOpenRef = useRef<string | null>(null);
  const [openTick, setOpenTick] = useState(0);
  const consumePendingOpen = useCallback(() => {
    const path = pendingOpenRef.current;
    pendingOpenRef.current = null;
    return path || undefined;
  }, []);

  // State below is reset during render (not in effects) when the project or selection
  // changes, so no effect can ever persist one selection's files under another's key.
  const [loadedSlug, setLoadedSlug] = useState(slug);
  if (loadedSlug !== slug) {
    setLoadedSlug(slug);
    setSelectedRepo("");
    setSelectedWorktree("");
    setWorktreesByRepo({});
    setWorktreeDefaults({});
    setWorktreesLoaded(false);
  }

  // Load the saved state from the server, seeding it once from this browser's old copy
  useEffect(() => {
    if (!slug) return;
    let active = true;
    const apply = (state: PersistedCodeState) => {
      if (!active) return;
      savedRef.current = state;
      setSelectedRepo(state.repo || "");
      setSelectedWorktree("");
      setTab(toPanelTab(state.sidebarTab));
      setDiffBase(state.diffBase === "tracked" ? "tracked" : "HEAD");
      setViewMode(state.viewMode === "diff" ? "diff" : "code");
      setStateSlug(slug);
    };
    api
      .projectUiState(slug)
      .then((res) => {
        const stored = res.code as PersistedCodeState | undefined;
        if (stored) {
          apply(stored);
          return;
        }
        const legacy = loadLegacyCodeState(slug);
        apply(legacy);
        if (active && Object.keys(legacy).length > 0) {
          api.saveProjectUiState(slug, "code", legacy).catch(() => {});
        }
      })
      .catch(() => apply({}));
    return () => {
      active = false;
    };
  }, [slug]);

  const selectionKey = `${slug}::${worktreeStateKey(selectedRepo, selectedWorktree)}`;
  const [loadedSelection, setLoadedSelection] = useState<string | null>(null);
  if (loadedSelection !== selectionKey) {
    const key = worktreeStateKey(selectedRepo, selectedWorktree);
    const file = (selectedRepo && savedRef.current.fileByWorktree?.[key]) || null;
    setLoadedSelection(selectionKey);
    setEntriesByDir({});
    setLoadingDirs(new Set());
    setChangesData(null);
    setFilter("");
    setSearchResults(null);
    setLoadError(null);
    setActivePath(file);
    setCursorPath(file);
    setExpandedDirs(new Set((selectedRepo && savedRef.current.expandedByWorktree?.[key]) || []));
  }

  const chooseRepo = useCallback(
    (repo: string) => {
      if (!repo) return;
      pendingOpenRef.current = null;
      if (repo !== selectedRepo) setSelectedWorktree("");
      setSelectedRepo(repo);
      updatePersisted((prev) => ({ ...prev, repo }));
    },
    [selectedRepo, updatePersisted]
  );

  const chooseWorktree = useCallback(
    (repo: string, worktree: string) => {
      if (!repo || !worktree) return;
      pendingOpenRef.current = null;
      setSelectedRepo(repo);
      setSelectedWorktree(worktree);
      updatePersisted((prev) => ({
        ...prev,
        repo,
        worktreeByRepo: { ...(prev.worktreeByRepo || {}), [repo]: worktree },
      }));
    },
    [updatePersisted]
  );

  // Restore the last opened repo for this project, or fall back to the first one
  useEffect(() => {
    if (!stateLoaded || repoNames.length === 0 || repoNames.includes(selectedRepo)) return;
    const remembered = savedRef.current.repo;
    setSelectedWorktree("");
    setSelectedRepo(remembered && repoNames.includes(remembered) ? remembered : repoNames[0]);
  }, [stateLoaded, repoNames, selectedRepo]);

  // Discover git worktrees and the runtime/branch default for each repository
  useEffect(() => {
    if (!enabled || !slug) return;
    let active = true;
    api
      .projectWorktrees(slug)
      .then((res) => {
        if (!active) return;
        setWorktreesByRepo(res.repos || {});
        setWorktreeDefaults(res.defaults || {});
      })
      .catch(() => {
        // fall back to each repository's own checkout
      })
      .finally(() => {
        if (active) setWorktreesLoaded(true);
      });
    return () => {
      active = false;
    };
  }, [enabled, slug, sources, repoTick]);

  const worktrees = useMemo(
    () => (selectedRepo ? worktreesByRepo[selectedRepo] || [] : []),
    [selectedRepo, worktreesByRepo]
  );

  // Restore the chosen worktree for this repo, else the one running in the local runtime
  useEffect(() => {
    if (!selectedRepo || !worktreesLoaded) return;
    if (worktrees.length === 0) {
      setSelectedWorktree("");
      return;
    }
    if (worktrees.some((w) => w.path === selectedWorktree)) return;
    const saved = savedRef.current.worktreeByRepo?.[selectedRepo];
    if (saved && worktrees.some((w) => w.path === saved)) {
      setSelectedWorktree(saved);
      return;
    }
    setSelectedWorktree(
      worktreeDefaults[selectedRepo]?.path ||
        worktrees.find((w) => w.is_default)?.path ||
        worktrees[0].path
    );
  }, [selectedRepo, selectedWorktree, worktrees, worktreesLoaded, worktreeDefaults]);

  const selectedWorktreeInfo = useMemo(
    () => worktrees.find((w) => w.path === selectedWorktree) || null,
    [worktrees, selectedWorktree]
  );
  const worktreeParam = selectedWorktree || undefined;

  /** True once the repository and worktree to read from are settled. */
  const ready = Boolean(
    slug &&
      stateLoaded &&
      selectedRepo &&
      repoNames.includes(selectedRepo) &&
      worktreesLoaded &&
      (worktrees.length === 0 || selectedWorktreeInfo)
  );
  const live = enabled && ready;

  useEffect(() => {
    if (!stateLoaded) return;
    updatePersisted((prev) => ({ ...prev, sidebarTab: tab, diffBase, viewMode }));
  }, [stateLoaded, tab, diffBase, viewMode, updatePersisted]);

  // Remember the open file and expanded folders for each (repo, worktree)
  useEffect(() => {
    if (!ready) return;
    const key = worktreeStateKey(selectedRepo, selectedWorktree);
    updatePersisted((prev) => {
      const files = touchEntry(prev.fileByWorktree, key, activePath || undefined);
      const expanded = touchEntry(
        prev.expandedByWorktree,
        key,
        expandedDirs.size > 0 ? Array.from(expandedDirs) : undefined
      );
      return { ...prev, repo: selectedRepo, fileByWorktree: files, expandedByWorktree: expanded };
    });
  }, [ready, selectedRepo, selectedWorktree, activePath, expandedDirs, updatePersisted]);

  // Live updates while files change on disk
  useEffect(() => {
    if (!live) return;
    const qs = worktreeParam ? `?${new URLSearchParams({ worktree: worktreeParam })}` : "";
    const es = new EventSource(
      `/api/projects/${encodeURIComponent(slug)}/sources/${encodeURIComponent(selectedRepo)}/watch${qs}`
    );
    es.addEventListener("change", refresh);
    return () => {
      es.removeEventListener("change", refresh);
      es.close();
    };
  }, [live, slug, selectedRepo, worktreeParam, refresh]);

  // Git changes + root directory listing
  useEffect(() => {
    if (!live) return;
    let active = true;
    Promise.all([
      api.sourceChanges(slug, selectedRepo, diffBase, worktreeParam),
      api.sourceTree(slug, selectedRepo, "", worktreeParam),
    ])
      .then(([changes, root]) => {
        if (!active) return;
        setLoadError(null);
        setChangesData(changes);
        setEntriesByDir((prev) => ({ ...prev, "": root.entries }));
      })
      .catch((err: Error) => {
        if (active) setLoadError(err.message);
      });
    return () => {
      active = false;
    };
  }, [live, slug, selectedRepo, worktreeParam, diffBase, repoTick]);

  // With nothing open yet, start on the first changed file
  useEffect(() => {
    if (isNeovimMode || activePath || !changesData || changesData.changes.length === 0) return;
    const first = changesData.changes.find((c) => c.status !== "D") || changesData.changes[0];
    setViewMode(first.status === "D" ? "diff" : "code");
    setActivePath(first.path);
    setCursorPath(first.path);
  }, [isNeovimMode, activePath, changesData]);

  // Load and refresh expanded folders (including those restored from the last session)
  useEffect(() => {
    if (!live || expandedDirs.size === 0) return;
    let active = true;
    Promise.all(
      Array.from(expandedDirs).map((dir) =>
        api
          .sourceTree(slug, selectedRepo, dir, worktreeParam)
          .then((res) => [dir, res.entries] as const)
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
      setLoadingDirs(new Set());
    });
    return () => {
      active = false;
    };
  }, [live, slug, selectedRepo, worktreeParam, repoTick, expandedDirs]);

  // File search
  useEffect(() => {
    const query = filter.trim();
    if (!live || !query) {
      setSearchResults(null);
      return;
    }
    let active = true;
    const timer = window.setTimeout(() => {
      api
        .sourceFiles(slug, selectedRepo, query, 120, worktreeParam)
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
  }, [live, slug, selectedRepo, worktreeParam, filter, repoTick]);

  const toggleDir = useCallback(
    (dir: string) => {
      if (!expandedDirs.has(dir) && !entriesByDir[dir]) {
        setLoadingDirs((prev) => new Set(prev).add(dir));
      }
      setExpandedDirs((prev) => {
        const next = new Set(prev);
        if (next.has(dir)) next.delete(dir);
        else next.add(dir);
        return next;
      });
    },
    [expandedDirs, entriesByDir]
  );
  const collapseAll = useCallback(() => setExpandedDirs(new Set()), []);

  const openFile = useCallback(
    (path: string, mode: CodeViewMode = "code") => {
      setActivePath(path);
      setCursorPath(path);
      if (isNeovimMode) {
        pendingOpenRef.current = path;
        setOpenTick((t) => t + 1);
      } else {
        setViewMode(mode);
      }
      onOpenFile();
    },
    [isNeovimMode, onOpenFile]
  );

  const changeStatusByPath = useMemo(() => {
    const map = new Map<string, string>();
    for (const change of changesData?.changes || []) map.set(change.path, change.status);
    return map;
  }, [changesData]);

  const dirtyDirs = useMemo(() => {
    const dirs = new Set<string>();
    for (const change of changesData?.changes || []) {
      const parts = change.path.split("/");
      for (let i = 1; i < parts.length; i += 1) dirs.add(parts.slice(0, i).join("/"));
    }
    return dirs;
  }, [changesData]);

  const activeChange: RepoChangeItem | null = useMemo(
    () => changesData?.changes.find((c) => c.path === activePath) || null,
    [activePath, changesData]
  );

  useEffect(
    () =>
      subscribeDuskCommands((cmd) => {
        if (cmd.type === "code:select-worktree") chooseWorktree(cmd.repo, cmd.worktree);
        else if (cmd.type === "code:select-repo") chooseRepo(cmd.repo);
        else if (cmd.type === "mode:code" && cmd.tab) {
          setFilter("");
          setTab(cmd.tab);
        }
      }),
    [chooseRepo, chooseWorktree]
  );

  return useMemo(
    () => ({
      repoNames,
      selectedRepo,
      worktrees,
      selectedWorktree,
      selectedWorktreeInfo,
      worktreeParam,
      ready,
      chooseRepo,
      chooseWorktree,
      tab,
      setTab,
      diffBase,
      setDiffBase,
      viewMode,
      setViewMode,
      changesData,
      changeStatusByPath,
      dirtyDirs,
      activeChange,
      entriesByDir,
      expandedDirs,
      loadingDirs,
      toggleDir,
      collapseAll,
      filter,
      setFilter,
      searchResults,
      activePath,
      cursorPath,
      setCursorPath,
      openFile,
      openTick,
      consumePendingOpen,
      loadError,
      repoTick,
      refresh,
      isNeovimMode,
    }),
    [
      repoNames,
      selectedRepo,
      worktrees,
      selectedWorktree,
      selectedWorktreeInfo,
      worktreeParam,
      ready,
      chooseRepo,
      chooseWorktree,
      tab,
      diffBase,
      viewMode,
      changesData,
      changeStatusByPath,
      dirtyDirs,
      activeChange,
      entriesByDir,
      expandedDirs,
      loadingDirs,
      toggleDir,
      collapseAll,
      filter,
      searchResults,
      activePath,
      cursorPath,
      openFile,
      openTick,
      consumePendingOpen,
      loadError,
      repoTick,
      refresh,
      isNeovimMode,
    ]
  );
}

export type CodeWorkspace = ReturnType<typeof useCodeWorkspaceState>;

export const CodeWorkspaceContext = createContext<CodeWorkspace | null>(null);

export function useCodeWorkspace(): CodeWorkspace {
  const value = useContext(CodeWorkspaceContext);
  if (!value) throw new Error("useCodeWorkspace must be used inside a project");
  return value;
}
