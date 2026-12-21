import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Link,
  NavLink,
  Outlet,
  useLocation,
  useNavigate,
  useOutletContext,
  useParams,
} from "react-router-dom";
import {
  ArrowLeft,
  BookOpen,
  Code2,
  FolderGit2,
  GitBranch,
  Keyboard,
  LayoutDashboard,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  PenTool,
  Search,
  Server,
  Settings,
  ShieldCheck,
  Sun,
  Terminal,
} from "lucide-react";
import { api, type TreeNode } from "../api";
import { AgentTerminalDrawer } from "../components/AgentTerminalDrawer";
import { CommandPalette, type PaletteItem } from "../components/CommandPalette";
import { FileTree } from "../components/FileTree";
import { KeybindingsModal } from "../components/KeybindingsModal";
import { WhichKeyPopup } from "../components/WhichKeyPopup";
import {
  dispatchDuskCommand,
  isEditableElement,
  isInsideTerminal,
  matchTerminalEscapeKey,
  subscribeDuskCommands,
  type ActivePane,
} from "../keybindings";
import { useTheme } from "../theme";

const HIDDEN_ROOT_NAMES = new Set([
  "_meta",
  "Home.md",
  "AGENTS.md",
  "CLAUDE.md",
  "README.md",
]);

const DOCS_SIDEBAR_WIDTH_KEY = "dusk.docs.sidebar.width";
const DOCS_SIDEBAR_COLLAPSED_KEY = "dusk.docs.sidebar.collapsed";
const DOCS_SIDEBAR_DEFAULT_WIDTH = 256;
const DOCS_SIDEBAR_MIN_WIDTH = 200;
const DOCS_SIDEBAR_MAX_WIDTH = 520;

function loadDocsSidebarWidth(): number {
  try {
    const raw = Number(window.localStorage.getItem(DOCS_SIDEBAR_WIDTH_KEY));
    if (Number.isFinite(raw) && raw >= DOCS_SIDEBAR_MIN_WIDTH && raw <= DOCS_SIDEBAR_MAX_WIDTH) {
      return raw;
    }
  } catch {
    // ignore
  }
  return DOCS_SIDEBAR_DEFAULT_WIDTH;
}

function loadDocsSidebarCollapsed(): boolean {
  try {
    return window.localStorage.getItem(DOCS_SIDEBAR_COLLAPSED_KEY) === "true";
  } catch {
    return false;
  }
}

function isVaultMetaNode(node: TreeNode): boolean {
  return HIDDEN_ROOT_NAMES.has(node.name);
}

function flattenVaultPages(nodes: TreeNode[]): TreeNode[] {
  const out: TreeNode[] = [];
  for (const n of nodes) {
    if (n.kind === "folder") {
      if (n.children) out.push(...flattenVaultPages(n.children));
    } else {
      out.push(n);
    }
  }
  return out;
}

export interface ActiveCodeContext {
  repo: string | null;
  worktree: string | null;
  path: string | null;
  openFile: (path: string) => void;
}

export interface ProjectOutletContext {
  previousPage: string | null;
  goToPreviousPage: () => void;
  refreshTree: () => void;
  refreshTick: number;
  sources: Record<string, string>;
  activePane: ActivePane;
  setActivePane: (pane: ActivePane) => void;
  setActiveCodeContext: (ctx: ActiveCodeContext | null) => void;
}

export function useProjectHistory(): ProjectOutletContext {
  return useOutletContext<ProjectOutletContext>();
}

type PaletteKind = "files" | "projects" | "worktrees" | "repos" | null;

export function ProjectLayout() {
  const { slug = "" } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const { theme, toggle } = useTheme();

  const [tree, setTree] = useState<TreeNode[]>([]);
  const [projectName, setProjectName] = useState(slug);
  const [sources, setSources] = useState<Record<string, string>>({});
  const [searchText, setSearchText] = useState("");
  const [showHidden, setShowHidden] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(loadDocsSidebarCollapsed);
  const [sidebarWidth, setSidebarWidth] = useState<number>(loadDocsSidebarWidth);
  const [resizingSidebar, setResizingSidebar] = useState(false);
  const [terminalOpen, setTerminalOpen] = useState(false);
  const [runningTerminals, setRunningTerminals] = useState(0);
  const [treeError, setTreeError] = useState<string | null>(null);
  const [pageHistory, setPageHistory] = useState<string[]>([]);
  const poppingRef = useRef(false);

  const [activePane, setActivePane] = useState<ActivePane>("main");
  const [pendingPrefix, setPendingPrefix] = useState<string | null>(null);
  const [helpOpen, setHelpOpen] = useState(false);
  const [paletteKind, setPaletteKind] = useState<PaletteKind>(null);
  const [paletteItems, setPaletteItems] = useState<PaletteItem[]>([]);
  const [paletteLoading, setPaletteLoading] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const activeCodeRef = useRef<ActiveCodeContext | null>(null);
  const setActiveCodeContext = useCallback((ctx: ActiveCodeContext | null) => {
    activeCodeRef.current = ctx;
  }, []);

  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const mainScrollRef = useRef<HTMLElement | null>(null);
  const prefixTimerRef = useRef<number | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  const [treeTick, setTreeTick] = useState(0);
  const refreshTree = useCallback(() => setTreeTick((t) => t + 1), []);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(null), 2000);
  }, []);

  const clearPrefix = useCallback(() => {
    setPendingPrefix(null);
    if (prefixTimerRef.current) {
      window.clearTimeout(prefixTimerRef.current);
      prefixTimerRef.current = null;
    }
  }, []);

  const startPrefix = useCallback((next: string) => {
    setPendingPrefix(next);
    if (prefixTimerRef.current) window.clearTimeout(prefixTimerRef.current);
    prefixTimerRef.current = window.setTimeout(() => {
      setPendingPrefix(null);
      prefixTimerRef.current = null;
    }, 2000);
  }, []);

  // Live vault watcher: auto-refresh sidebar tree & currently open docs when files change on disk
  useEffect(() => {
    if (!slug) return;
    const es = new EventSource(`/api/projects/${encodeURIComponent(slug)}/watch`);
    const onChange = () => refreshTree();
    es.addEventListener("change", onChange);
    return () => {
      es.removeEventListener("change", onChange);
      es.close();
    };
  }, [slug, refreshTree]);

  useEffect(() => {
    let active = true;
    api
      .listTerminals(slug)
      .then((res) => {
        if (active) setRunningTerminals(res.sessions.filter((s) => s.alive).length);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [slug]);

  useEffect(() => {
    let active = true;
    setTreeError(null);
    Promise.all([api.tree(slug), api.dashboard(slug)])
      .then(([treeRes, dashRes]) => {
        if (!active) return;
        setTree(treeRes.tree);
        setProjectName(dashRes.project.name);
        setSources(dashRes.project.sources || {});
      })
      .catch((err: Error) => {
        if (active) setTreeError(err.message);
      });
    return () => {
      active = false;
    };
  }, [slug, treeTick]);

  const sourceCount = Object.keys(sources).length;

  const activePagePath = useMemo(() => {
    const match = location.pathname.match(/^\/projects\/[^/]+\/page\/(.+?)\/?$/);
    if (!match) return null;
    return match[1]
      .split("/")
      .map((seg) => {
        try {
          return decodeURIComponent(seg);
        } catch {
          return seg;
        }
      })
      .join("/");
  }, [location.pathname]);

  useEffect(() => {
    setPageHistory([]);
    poppingRef.current = false;
  }, [slug]);

  useEffect(() => {
    if (!activePagePath) return;
    if (poppingRef.current) {
      poppingRef.current = false;
      return;
    }
    setPageHistory((prev) =>
      prev[prev.length - 1] === activePagePath ? prev : [...prev, activePagePath]
    );
  }, [activePagePath]);

  const previousPage =
    pageHistory.length >= 2 && pageHistory[pageHistory.length - 1] === activePagePath
      ? pageHistory[pageHistory.length - 2]
      : null;

  const goToPreviousPage = useCallback(() => {
    if (pageHistory.length < 2) return;
    const next = pageHistory.slice(0, -1);
    const target = next[next.length - 1];
    poppingRef.current = true;
    setPageHistory(next);
    const encoded = target.split("/").map(encodeURIComponent).join("/");
    navigate(`/projects/${encodeURIComponent(slug)}/page/${encoded}`);
  }, [pageHistory, navigate, slug]);

  const isCodeView = useMemo(
    () => /^\/projects\/[^/]+\/code(?:\/|$)/.test(location.pathname),
    [location.pathname]
  );

  const isRuntimeView = useMemo(
    () => /^\/projects\/[^/]+\/runtime(?:\/|$)/.test(location.pathname),
    [location.pathname]
  );

  const isExcalidrawPage = Boolean(
    activePagePath &&
      (activePagePath.endsWith(".excalidraw.md") || activePagePath.endsWith(".excalidraw"))
  );

  const isFullBleedMain = isExcalidrawPage || isCodeView || isRuntimeView;

  const docsTargetHref = useMemo(() => {
    const lastPage = pageHistory[pageHistory.length - 1] || "systems/overview.md";
    const encoded = lastPage.split("/").map(encodeURIComponent).join("/");
    return `/projects/${encodeURIComponent(slug)}/page/${encoded}`;
  }, [pageHistory, slug]);

  const codeTargetHref = `/projects/${encodeURIComponent(slug)}/code`;

  const visibleTree = useMemo(
    () => (showHidden ? tree : tree.filter((node) => !isVaultMetaNode(node))),
    [tree, showHidden]
  );

  const hiddenCount = useMemo(() => tree.filter(isVaultMetaNode).length, [tree]);

  // Persist Docs sidebar collapsed state & width
  useEffect(() => {
    try {
      window.localStorage.setItem(DOCS_SIDEBAR_COLLAPSED_KEY, String(sidebarCollapsed));
    } catch {
      // ignore
    }
  }, [sidebarCollapsed]);

  useEffect(() => {
    if (resizingSidebar) return;
    try {
      window.localStorage.setItem(DOCS_SIDEBAR_WIDTH_KEY, String(Math.round(sidebarWidth)));
    } catch {
      // ignore
    }
  }, [sidebarWidth, resizingSidebar]);

  // Drag-to-resize Docs sidebar on its right border
  useEffect(() => {
    if (!resizingSidebar) return;
    const onMove = (e: MouseEvent) => {
      const maxAllowed = Math.min(DOCS_SIDEBAR_MAX_WIDTH, Math.max(DOCS_SIDEBAR_MIN_WIDTH + 60, window.innerWidth - 360));
      const next = Math.min(maxAllowed, Math.max(DOCS_SIDEBAR_MIN_WIDTH, e.clientX));
      setSidebarWidth(next);
    };
    const onUp = () => setResizingSidebar(false);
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
  }, [resizingSidebar]);

  // Focus pane helper (blurs xterm cleanly when leaving terminal, focuses xterm when entering)
  const focusPane = useCallback(
    (target: ActivePane) => {
      if (target === "terminal") {
        setTerminalOpen(true);
        setActivePane("terminal");
        window.setTimeout(() => dispatchDuskCommand({ type: "terminal:focus" }), 40);
        return;
      }
      if (target === "sidebar" && !isCodeView && sidebarCollapsed) {
        setSidebarCollapsed(false);
      }
      if (document.activeElement instanceof HTMLElement && isInsideTerminal(document.activeElement)) {
        document.activeElement.blur();
      }
      setActivePane(target);
    },
    [isCodeView, sidebarCollapsed]
  );

  const toggleDocsSidebar = useCallback(() => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      if (next && activePane === "sidebar") {
        setActivePane("main");
      }
      return next;
    });
  }, [activePane]);

  const movePane = useCallback(
    (dir: "left" | "right") => {
      const order: ActivePane[] = terminalOpen
        ? ["sidebar", "main", "terminal"]
        : ["sidebar", "main"];
      const idx = order.indexOf(activePane);
      const nextIdx = Math.max(0, Math.min(order.length - 1, idx + (dir === "right" ? 1 : -1)));
      focusPane(order[nextIdx]);
    },
    [terminalOpen, activePane, focusPane]
  );

  // If terminal closes while focused, return focus to main pane
  useEffect(() => {
    if (!terminalOpen && activePane === "terminal") {
      setActivePane("main");
    }
  }, [terminalOpen, activePane]);

  // Populate CommandPalette items whenever opened
  const loadCodeFilesForPalette = useCallback(
    (query: string) => {
      const ctx = activeCodeRef.current;
      const repo = ctx?.repo || Object.keys(sources)[0];
      if (!repo) {
        setPaletteItems([]);
        return;
      }
      setPaletteLoading(true);
      api
        .sourceFiles(slug, repo, query, 120, ctx?.worktree || undefined)
        .then((res) => {
          setPaletteItems(
            res.files.map((f) => ({
              id: f.path,
              title: f.name,
              subtitle: f.path,
              badge: f.language,
              icon: "code",
              onSelect: () => {
                if (activeCodeRef.current) {
                  activeCodeRef.current.openFile(f.path);
                } else {
                  navigate(codeTargetHref);
                }
              },
            }))
          );
        })
        .catch(() => setPaletteItems([]))
        .finally(() => setPaletteLoading(false));
    },
    [slug, sources, navigate, codeTargetHref]
  );

  useEffect(() => {
    if (!paletteKind) return;
    if (paletteKind === "files") {
      if (isCodeView) {
        loadCodeFilesForPalette("");
        return;
      }
      const pages = flattenVaultPages(tree);
      setPaletteItems(
        pages.map((p) => ({
          id: p.path,
          title: p.name.replace(/\.excalidraw\.md$/, "").replace(/\.md$/, ""),
          subtitle: p.path,
          badge: p.type || undefined,
          icon: "file",
          onSelect: () => {
            const encoded = p.path.split("/").map(encodeURIComponent).join("/");
            navigate(`/projects/${encodeURIComponent(slug)}/page/${encoded}`);
            setActivePane("main");
          },
        }))
      );
      setPaletteLoading(false);
      return;
    }

    if (paletteKind === "projects") {
      setPaletteLoading(true);
      api
        .projects()
        .then((res) => {
          setPaletteItems(
            res.projects.map((p) => ({
              id: p.slug,
              title: p.name,
              subtitle: p.vault_path,
              badge: p.slug === slug ? "current" : `${Object.keys(p.sources || {}).length} repos`,
              icon: "project",
              onSelect: () => {
                navigate(`/projects/${encodeURIComponent(p.slug)}/page/systems/overview.md`);
              },
            }))
          );
        })
        .catch(() => setPaletteItems([]))
        .finally(() => setPaletteLoading(false));
      return;
    }

    if (paletteKind === "worktrees") {
      setPaletteLoading(true);
      api
        .projectWorktrees(slug)
        .then((res) => {
          const items: PaletteItem[] = [];
          for (const [repoName, wts] of Object.entries(res.repos || {})) {
            for (const wt of wts) {
              items.push({
                id: `${repoName}:${wt.path}`,
                title: `${repoName} · ${wt.branch || (wt.detached ? "detached" : wt.name)}`,
                subtitle: wt.path,
                badge: wt.is_main ? "main" : wt.head || wt.name,
                icon: "worktree",
                onSelect: () => {
                  if (!isCodeView) navigate(codeTargetHref);
                  window.setTimeout(() => {
                    dispatchDuskCommand({
                      type: "code:select-worktree",
                      repo: repoName,
                      worktree: wt.path,
                    });
                  }, 40);
                },
              });
            }
          }
          setPaletteItems(items);
        })
        .catch(() => setPaletteItems([]))
        .finally(() => setPaletteLoading(false));
      return;
    }

    if (paletteKind === "repos") {
      setPaletteItems(
        Object.entries(sources).map(([name, path]) => ({
          id: name,
          title: name,
          subtitle: path,
          icon: "repo",
          onSelect: () => {
            if (!isCodeView) navigate(codeTargetHref);
            window.setTimeout(() => {
              dispatchDuskCommand({ type: "code:select-repo", repo: name });
            }, 40);
          },
        }))
      );
      setPaletteLoading(false);
    }
  }, [paletteKind, isCodeView, tree, slug, sources, navigate, codeTargetHref, loadCodeFilesForPalette]);

  // Execute global Dusk commands
  useEffect(() => {
    return subscribeDuskCommands((cmd) => {
      switch (cmd.type) {
        case "pane:move":
          movePane(cmd.dir);
          break;
        case "pane:focus":
          focusPane(cmd.pane);
          break;
        case "sidebar:toggle":
          if (!isCodeView) toggleDocsSidebar();
          break;
        case "mode:docs":
          navigate(docsTargetHref);
          break;
        case "mode:code":
          if (!isCodeView) navigate(codeTargetHref);
          break;
        case "nav:back":
          goToPreviousPage();
          break;
        case "nav:settings":
          navigate("/settings");
          break;
        case "nav:vault":
          navigate(`/projects/${encodeURIComponent(slug)}/${cmd.view}`);
          setActivePane("main");
          break;
        case "nav:search":
          if (!isCodeView) {
            if (sidebarCollapsed) setSidebarCollapsed(false);
            setActivePane("sidebar");
            window.setTimeout(() => searchInputRef.current?.focus(), 20);
          }
          break;
        case "palette:open":
          setPaletteKind(cmd.kind);
          break;
        case "help:toggle":
          setHelpOpen((o) => !o);
          break;
        case "copy:path": {
          const path = isCodeView ? activeCodeRef.current?.path : activePagePath;
          if (path) {
            navigator.clipboard?.writeText(path).catch(() => {});
            showToast(`Copied: ${path}`);
          } else {
            showToast("No active file to copy");
          }
          break;
        }
        case "terminal:toggle":
          setTerminalOpen((open) => {
            const next = !open;
            if (next) {
              setActivePane("terminal");
              window.setTimeout(() => dispatchDuskCommand({ type: "terminal:focus" }), 40);
            } else {
              setActivePane("main");
            }
            return next;
          });
          break;
        case "terminal:new":
          if (!terminalOpen) {
            setTerminalOpen(true);
            setActivePane("terminal");
          }
          break;
        case "scroll:lines":
          if (!isCodeView && activePane === "main" && mainScrollRef.current) {
            mainScrollRef.current.scrollBy({ top: cmd.delta * 48, behavior: "auto" });
          }
          break;
        case "scroll:half-page":
          if (!isCodeView && activePane === "main" && mainScrollRef.current) {
            const h = mainScrollRef.current.clientHeight * 0.5;
            mainScrollRef.current.scrollBy({
              top: cmd.dir === "down" ? h : -h,
              behavior: "smooth",
            });
          }
          break;
        case "scroll:edge":
          if (!isCodeView && activePane === "main" && mainScrollRef.current) {
            mainScrollRef.current.scrollTo({
              top: cmd.edge === "top" ? 0 : mainScrollRef.current.scrollHeight,
              behavior: "smooth",
            });
          }
          break;
      }
    });
  }, [
    movePane,
    focusPane,
    navigate,
    docsTargetHref,
    codeTargetHref,
    isCodeView,
    goToPreviousPage,
    slug,
    activePagePath,
    showToast,
    terminalOpen,
    activePane,
    toggleDocsSidebar,
    sidebarCollapsed,
  ]);

  // Global keyboard listener (Neovim Space leader + tmux Ctrl+b prefix + Alt escape hatches)
  useEffect(() => {
    const sendAgentPrompt = (text: string, toastMsg: string) => {
      if (!terminalOpen) {
        setTerminalOpen(true);
        setActivePane("terminal");
        window.setTimeout(
          () => dispatchDuskCommand({ type: "terminal:send", text, toast: toastMsg }),
          120
        );
      } else {
        dispatchDuskCommand({ type: "terminal:send", text, toast: toastMsg });
      }
    };

    const onKeyDown = (e: KeyboardEvent) => {
      // Cmd/Ctrl+J always toggles Agent Terminal
      if ((e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase() === "j") {
        e.preventDefault();
        clearPrefix();
        dispatchDuskCommand({ type: "terminal:toggle" });
        return;
      }

      // Cmd/Ctrl+\ toggles Docs side panel
      if ((e.metaKey || e.ctrlKey) && !e.altKey && e.key === "\\" && !isCodeView) {
        e.preventDefault();
        clearPrefix();
        dispatchDuskCommand({ type: "sidebar:toggle" });
        return;
      }

      // When a modal or palette is open, let it own the keyboard
      if (helpOpen || paletteKind) return;

      // Alt+h/l/z/n/1..9 work everywhere (outside terminal; inside terminal XtermPane handles them)
      const termEsc = matchTerminalEscapeKey(e);
      if (termEsc) {
        if (!isInsideTerminal(document.activeElement)) {
          e.preventDefault();
          clearPrefix();
          dispatchDuskCommand(termEsc);
        }
        return;
      }

      // Inside .xterm: do NOT intercept anything else (Ctrl+b, Esc, Space, etc. go straight to CLI)
      if (isInsideTerminal(document.activeElement)) return;

      // Inside normal inputs/selects/textareas: only let Esc blur them cleanly
      if (isEditableElement(document.activeElement)) return;

      // Never hijack Cmd+... browser shortcuts (Cmd+R, Cmd+L, Cmd+C, Cmd+F, etc.)
      if (e.metaKey) return;

      // Handle pending multi-key chords first
      if (pendingPrefix) {
        e.preventDefault();
        if (e.key === "Escape" || (e.ctrlKey && e.key === "[")) {
          clearPrefix();
          return;
        }
        const k = e.key;

        if (pendingPrefix === "Space") {
          if (k === "f") {
            startPrefix("Space f");
            return;
          }
          if (k === "g") {
            startPrefix("Space g");
            return;
          }
          if (k === "a") {
            startPrefix("Space a");
            return;
          }
          if (k === "v") {
            startPrefix("Space v");
            return;
          }
          clearPrefix();
          if (k === "d") dispatchDuskCommand({ type: "mode:docs" });
          else if (k === "c") dispatchDuskCommand({ type: "mode:code" });
          else if (k === "e") dispatchDuskCommand({ type: "pane:focus", pane: "sidebar" });
          else if (k === "b") dispatchDuskCommand({ type: "sidebar:toggle" });
          else if (k === "t") dispatchDuskCommand({ type: "terminal:toggle" });
          else if (k === "p") dispatchDuskCommand({ type: "palette:open", kind: "projects" });
          else if (k === ",") dispatchDuskCommand({ type: "nav:settings" });
          return;
        }

        if (pendingPrefix === "Space f") {
          clearPrefix();
          if (k === "f") dispatchDuskCommand({ type: "palette:open", kind: "files" });
          else if (k === "g") dispatchDuskCommand({ type: "nav:search" });
          else if (k === "p") dispatchDuskCommand({ type: "copy:path" });
          return;
        }

        if (pendingPrefix === "Space g") {
          clearPrefix();
          if (k === "s") {
            if (!isCodeView) navigate(codeTargetHref);
            window.setTimeout(
              () => dispatchDuskCommand({ type: "mode:code", tab: "changes" }),
              30
            );
          } else if (k === "w") {
            dispatchDuskCommand({ type: "palette:open", kind: "worktrees" });
          } else if (k === "r") {
            dispatchDuskCommand({ type: "palette:open", kind: "repos" });
          } else if (k === "d") {
            if (isCodeView) dispatchDuskCommand({ type: "code:toggle-diff-layout" });
            else dispatchDuskCommand({ type: "nav:vault", view: "diagrams" });
          }
          return;
        }

        if (pendingPrefix === "Space a") {
          clearPrefix();
          if (k === "a") {
            const path = isCodeView ? activeCodeRef.current?.path : activePagePath;
            if (path) sendAgentPrompt(`${path} `, `Sent to Agent: ${path}`);
            else showToast("No active file to send");
          } else if (k === "b") {
            sendAgentPrompt(
              `Use Dusk MCP (select_project "${slug}") to inspect the source repository and bootstrap the initial systems/, reference/, and decisions/ docs for "${projectName}", then run audit().`,
              "Inserted Bootstrap docs prompt"
            );
          } else if (k === "d") {
            sendAgentPrompt(
              `Run refresh_queue() for project "${slug}" via Dusk MCP, inspect the tracked branch changes, update drifted pages and last_validated_commit, and verify audit() is clean.`,
              "Inserted Audit & close drift prompt"
            );
          }
          return;
        }

        if (pendingPrefix === "Space v") {
          clearPrefix();
          if (k === "a") dispatchDuskCommand({ type: "nav:vault", view: "audit" });
          else if (k === "g") dispatchDuskCommand({ type: "nav:vault", view: "git" });
          else if (k === "d") dispatchDuskCommand({ type: "nav:vault", view: "dashboard" });
          else if (k === "s") dispatchDuskCommand({ type: "nav:vault", view: "sources" });
          else if (k === "r") dispatchDuskCommand({ type: "nav:vault", view: "runtime" });
          return;
        }

        if (pendingPrefix === "Ctrl+b") {
          clearPrefix();
          if (k === "c") dispatchDuskCommand({ type: "terminal:new" });
          else if (k === "n") dispatchDuskCommand({ type: "terminal:cycle", delta: 1 });
          else if (k === "p") dispatchDuskCommand({ type: "terminal:cycle", delta: -1 });
          else if (k === "z") dispatchDuskCommand({ type: "terminal:zoom" });
          else if (k === "x") dispatchDuskCommand({ type: "terminal:close-active" });
          else if (k === "w") dispatchDuskCommand({ type: "palette:open", kind: "projects" });
          else if (k === "h") dispatchDuskCommand({ type: "pane:move", dir: "left" });
          else if (k === "l") dispatchDuskCommand({ type: "pane:move", dir: "right" });
          else if (k >= "1" && k <= "9") {
            dispatchDuskCommand({ type: "terminal:index", index: Number(k) - 1 });
          }
          return;
        }

        if (pendingPrefix === "g") {
          clearPrefix();
          if (k === "g") dispatchDuskCommand({ type: "scroll:edge", edge: "top" });
          return;
        }

        if (pendingPrefix === "]") {
          clearPrefix();
          if (k === "c") dispatchDuskCommand({ type: "code:diff-nav", dir: "next" });
          return;
        }

        if (pendingPrefix === "[") {
          clearPrefix();
          if (k === "c") dispatchDuskCommand({ type: "code:diff-nav", dir: "prev" });
          return;
        }

        clearPrefix();
        return;
      }

      // Prefix triggers
      if (e.ctrlKey && !e.shiftKey && !e.altKey) {
        const lower = e.key.toLowerCase();
        if (lower === "b") {
          e.preventDefault();
          startPrefix("Ctrl+b");
          return;
        }
        if (lower === "h") {
          e.preventDefault();
          dispatchDuskCommand({ type: "pane:move", dir: "left" });
          return;
        }
        if (lower === "l") {
          e.preventDefault();
          dispatchDuskCommand({ type: "pane:move", dir: "right" });
          return;
        }
        if (lower === "d") {
          e.preventDefault();
          dispatchDuskCommand({ type: "scroll:half-page", dir: "down" });
          return;
        }
        if (lower === "u") {
          e.preventDefault();
          dispatchDuskCommand({ type: "scroll:half-page", dir: "up" });
          return;
        }
        return;
      }

      if (e.altKey) return;

      // Single-key normal-mode bindings
      if (e.key === " ") {
        e.preventDefault();
        startPrefix("Space");
        return;
      }
      if (e.key === "g") {
        e.preventDefault();
        startPrefix("g");
        return;
      }
      if (e.key === "]") {
        e.preventDefault();
        startPrefix("]");
        return;
      }
      if (e.key === "[") {
        e.preventDefault();
        startPrefix("[");
        return;
      }
      if (e.key === "?") {
        e.preventDefault();
        dispatchDuskCommand({ type: "help:toggle" });
        return;
      }
      if (e.key === "/") {
        e.preventDefault();
        dispatchDuskCommand({ type: "nav:search" });
        return;
      }
      if (e.key === "G") {
        e.preventDefault();
        dispatchDuskCommand({ type: "scroll:edge", edge: "bottom" });
        return;
      }
      if (e.key === "j") {
        e.preventDefault();
        dispatchDuskCommand(
          activePane === "sidebar" ? { type: "tree:move", delta: 1 } : { type: "scroll:lines", delta: 1 }
        );
        return;
      }
      if (e.key === "k") {
        e.preventDefault();
        dispatchDuskCommand(
          activePane === "sidebar" ? { type: "tree:move", delta: -1 } : { type: "scroll:lines", delta: -1 }
        );
        return;
      }
      if (e.key === "J") {
        e.preventDefault();
        dispatchDuskCommand(
          activePane === "sidebar" ? { type: "tree:move", delta: 5 } : { type: "scroll:lines", delta: 5 }
        );
        return;
      }
      if (e.key === "K") {
        e.preventDefault();
        dispatchDuskCommand(
          activePane === "sidebar" ? { type: "tree:move", delta: -5 } : { type: "scroll:lines", delta: -5 }
        );
        return;
      }
      if (activePane === "sidebar" && (e.key === "Enter" || e.key === "l" || e.key === "o")) {
        e.preventDefault();
        dispatchDuskCommand({ type: "tree:open" });
        return;
      }
      if (activePane === "sidebar" && e.key === "h") {
        e.preventDefault();
        dispatchDuskCommand({ type: "tree:collapse" });
        return;
      }
      if (!isCodeView && (e.key === "H" || e.key === "Backspace")) {
        e.preventDefault();
        dispatchDuskCommand({ type: "nav:back" });
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    pendingPrefix,
    startPrefix,
    clearPrefix,
    helpOpen,
    paletteKind,
    activePane,
    isCodeView,
    navigate,
    codeTargetHref,
    activePagePath,
    slug,
    projectName,
    terminalOpen,
    showToast,
  ]);

  const outletContext = useMemo<ProjectOutletContext>(
    () => ({
      previousPage,
      goToPreviousPage,
      refreshTree,
      refreshTick: treeTick,
      sources,
      activePane,
      setActivePane,
      setActiveCodeContext,
    }),
    [
      previousPage,
      goToPreviousPage,
      refreshTree,
      treeTick,
      sources,
      activePane,
      setActiveCodeContext,
    ]
  );

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = searchText.trim();
    if (!trimmed) return;
    navigate(`/projects/${encodeURIComponent(slug)}/search?q=${encodeURIComponent(trimmed)}`);
    searchInputRef.current?.blur();
    setActivePane("main");
  };

  const navClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-2 rounded-md px-2.5 py-1.5 text-[13px] transition ${
      isActive
        ? "bg-neutral-200/80 font-medium text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
        : "text-neutral-600 hover:bg-neutral-200/50 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800/60 dark:hover:text-neutral-100"
    }`;

  const paletteMeta: Record<Exclude<PaletteKind, null>, { title: string; placeholder: string }> = {
    files: {
      title: isCodeView ? "Repo Files" : "Vault Pages",
      placeholder: isCodeView ? "Find file in repository…" : "Find page in vault…",
    },
    projects: {
      title: "Projects",
      placeholder: "Switch Dusk project…",
    },
    worktrees: {
      title: "Git Worktrees",
      placeholder: "Switch worktree / branch…",
    },
    repos: {
      title: "Source Repos",
      placeholder: "Switch linked repository…",
    },
  };

  return (
    <div className="flex h-screen overflow-hidden bg-white text-neutral-900 dark:bg-neutral-950 dark:text-neutral-100">
      {/* Left sidebar: full sidebar in Docs mode, compact icon rail in Source Code mode */}
      {isCodeView ? (
        <aside className="flex w-14 shrink-0 flex-col items-center justify-between border-r border-neutral-200 bg-neutral-50/70 py-3 dark:border-neutral-800/80 dark:bg-neutral-950">
          <div className="flex flex-col items-center gap-2">
            <Link
              to="/"
              title="All Projects"
              aria-label="All Projects"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <ArrowLeft className="h-4 w-4" />
            </Link>

            <div className="my-1 h-px w-6 bg-neutral-200 dark:bg-neutral-800" />

            <Link
              to={docsTargetHref}
              title="Documentation view (Space d)"
              aria-label="Documentation view"
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <BookOpen className="h-4 w-4" />
            </Link>

            <Link
              to={codeTargetHref}
              title="Source Code view (Space c)"
              aria-label="Source Code view"
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-neutral-900 text-white shadow-2xs dark:bg-neutral-100 dark:text-neutral-950"
            >
              <Code2 className="h-4 w-4" />
            </Link>

            <Link
              to={`/projects/${encodeURIComponent(slug)}/sources`}
              title="Manage linked repositories"
              aria-label="Manage linked repositories"
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <FolderGit2 className="h-4 w-4" />
            </Link>
          </div>

          <div className="flex flex-col items-center gap-2">
            <button
              type="button"
              onClick={() => setHelpOpen(true)}
              title="Keyboard shortcuts (?)"
              aria-label="Keyboard shortcuts"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <Keyboard className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={() => dispatchDuskCommand({ type: "terminal:toggle" })}
              title="Toggle Agent Terminal (Cmd/Ctrl+J or Space t)"
              aria-label="Toggle Agent Terminal"
              className={`relative inline-flex h-9 w-9 items-center justify-center rounded-lg transition ${
                terminalOpen
                  ? "bg-neutral-900 text-white dark:bg-neutral-100 dark:text-neutral-950"
                  : "text-neutral-500 hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
              }`}
            >
              <Terminal className="h-4 w-4" />
              {runningTerminals > 0 && (
                <span className="absolute top-1.5 right-1.5 h-1.5 w-1.5 rounded-full bg-emerald-500" />
              )}
            </button>

            <Link
              to="/settings"
              title="Settings (Space ,)"
              aria-label="Settings"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <Settings className="h-4 w-4" />
            </Link>

            <button
              type="button"
              onClick={toggle}
              title="Toggle theme"
              aria-label="Toggle theme"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
            </button>
          </div>
        </aside>
      ) : sidebarCollapsed ? (
        <aside className="flex w-12 shrink-0 flex-col items-center justify-between border-r border-neutral-200 bg-neutral-50/70 py-3 dark:border-neutral-800/80 dark:bg-neutral-950">
          <div className="flex flex-col items-center gap-2">
            <button
              type="button"
              onClick={toggleDocsSidebar}
              title="Expand sidebar (Cmd/Ctrl+\ or Space b)"
              aria-label="Expand sidebar"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <PanelLeftOpen className="h-4 w-4" />
            </button>

            <Link
              to="/"
              title="All Projects"
              aria-label="All Projects"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <ArrowLeft className="h-4 w-4" />
            </Link>

            <div className="my-1 h-px w-5 bg-neutral-200 dark:bg-neutral-800" />

            <Link
              to={docsTargetHref}
              title="Documentation view (Space d)"
              aria-label="Documentation view"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-neutral-900 text-white shadow-2xs dark:bg-neutral-100 dark:text-neutral-950"
            >
              <BookOpen className="h-4 w-4" />
            </Link>

            <Link
              to={codeTargetHref}
              title="Source Code view (Space c)"
              aria-label="Source Code view"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <Code2 className="h-4 w-4" />
            </Link>
          </div>

          <div className="flex flex-col items-center gap-2">
            <button
              type="button"
              onClick={() => setHelpOpen(true)}
              title="Keyboard shortcuts (?)"
              aria-label="Keyboard shortcuts"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <Keyboard className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={() => dispatchDuskCommand({ type: "terminal:toggle" })}
              title="Toggle Agent Terminal (Cmd/Ctrl+J or Space t)"
              aria-label="Toggle Agent Terminal"
              className={`relative inline-flex h-8 w-8 items-center justify-center rounded-lg transition ${
                terminalOpen
                  ? "bg-neutral-900 text-white dark:bg-neutral-100 dark:text-neutral-950"
                  : "text-neutral-500 hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
              }`}
            >
              <Terminal className="h-4 w-4" />
              {runningTerminals > 0 && (
                <span className="absolute top-1.5 right-1.5 h-1.5 w-1.5 rounded-full bg-emerald-500" />
              )}
            </button>

            <Link
              to="/settings"
              title="Settings (Space ,)"
              aria-label="Settings"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <Settings className="h-4 w-4" />
            </Link>

            <button
              type="button"
              onClick={toggle}
              title="Toggle theme"
              aria-label="Toggle theme"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
            </button>
          </div>
        </aside>
      ) : (
        <aside
          style={{ width: `${sidebarWidth}px` }}
          onMouseDownCapture={() => setActivePane("sidebar")}
          className={`relative flex shrink-0 flex-col bg-neutral-50/70 dark:bg-neutral-950 ${
            activePane === "sidebar"
              ? "border-r-2 border-r-[#ff9e64] shadow-[inset_0_2px_0_0_#ff9e64]"
              : "border-r border-neutral-200 dark:border-neutral-800/80"
          }`}
        >
          {/* Drag-to-resize handle on right border */}
          <div
            role="separator"
            aria-orientation="vertical"
            aria-label="Resize sidebar"
            onMouseDown={(e) => {
              e.preventDefault();
              setResizingSidebar(true);
            }}
            className={`group absolute inset-y-0 -right-1 z-20 w-2 cursor-col-resize ${
              resizingSidebar ? "bg-neutral-400/40 dark:bg-neutral-500/40" : ""
            }`}
          >
            <div className="mx-auto h-full w-px bg-transparent transition group-hover:bg-neutral-400 dark:group-hover:bg-neutral-500" />
          </div>

          <div className="flex items-center justify-between border-b border-neutral-200/80 px-3 py-3 dark:border-neutral-800/80">
            <Link
              to="/"
              className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1 text-xs font-medium text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Projects
            </Link>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => dispatchDuskCommand({ type: "terminal:toggle" })}
                title="Toggle Agent Terminal (Cmd/Ctrl+J or Space t)"
                aria-label="Toggle Agent Terminal"
                className={`inline-flex h-7 items-center gap-1 rounded-md px-2 text-xs font-medium transition ${
                  terminalOpen
                    ? "bg-neutral-900 text-white dark:bg-neutral-100 dark:text-neutral-950"
                    : "text-neutral-600 hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-300 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
                }`}
              >
                <Terminal className="h-3.5 w-3.5" />
                <span>Agent</span>
                {runningTerminals > 0 && (
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      terminalOpen ? "bg-emerald-400 dark:bg-emerald-600" : "bg-emerald-500"
                    }`}
                  />
                )}
              </button>
              <button
                type="button"
                onClick={() => setHelpOpen(true)}
                title="Keyboard shortcuts (?)"
                aria-label="Keyboard shortcuts"
                className="inline-flex h-7 w-7 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
              >
                <Keyboard className="h-3.5 w-3.5" />
              </button>
              <Link
                to="/settings"
                title="Settings (Space ,)"
                aria-label="Settings"
                className="inline-flex h-7 w-7 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
              >
                <Settings className="h-3.5 w-3.5" />
              </Link>
              <button
                type="button"
                onClick={toggle}
                aria-label="Toggle theme"
                className="inline-flex h-7 w-7 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
              >
                {theme === "light" ? <Moon className="h-3.5 w-3.5" /> : <Sun className="h-3.5 w-3.5" />}
              </button>
              <button
                type="button"
                onClick={toggleDocsSidebar}
                title="Collapse sidebar (Cmd/Ctrl+\ or Space b)"
                aria-label="Collapse sidebar"
                className="inline-flex h-7 w-7 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
              >
                <PanelLeftClose className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <div className="px-3.5 pt-3.5 pb-2">
            <div className="truncate text-sm font-semibold text-neutral-950 dark:text-neutral-50">
              {projectName}
            </div>

            {/* Primary mode switcher: Docs vs Source Code */}
            <div className="mt-2.5 grid grid-cols-2 gap-1 rounded-lg bg-neutral-200/70 p-0.5 dark:bg-neutral-900">
              <Link
                to={docsTargetHref}
                className="flex items-center justify-center gap-1.5 rounded-md bg-white py-1 text-xs font-medium text-neutral-950 shadow-2xs dark:bg-neutral-800 dark:text-neutral-50"
              >
                <BookOpen className="h-3.5 w-3.5" />
                <span>Docs</span>
              </Link>
              <Link
                to={codeTargetHref}
                className="flex items-center justify-center gap-1.5 rounded-md py-1 text-xs font-medium text-neutral-500 transition hover:text-neutral-900 dark:text-neutral-400 dark:hover:text-neutral-100"
              >
                <Code2 className="h-3.5 w-3.5" />
                <span>Code</span>
              </Link>
            </div>

            <form onSubmit={handleSearchSubmit} className="relative mt-2.5">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400" />
              <input
                ref={searchInputRef}
                type="search"
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Escape") {
                    e.preventDefault();
                    searchInputRef.current?.blur();
                  }
                }}
                placeholder="Search vault… (/)"
                className="w-full rounded-md border border-neutral-200 bg-white py-1.5 pr-2.5 pl-8 text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-100 dark:placeholder:text-neutral-500 dark:focus:border-neutral-600"
              />
            </form>
          </div>

          <nav className="space-y-0.5 px-2.5 py-1.5">
            <NavLink to={`/projects/${encodeURIComponent(slug)}/dashboard`} className={navClass}>
              <LayoutDashboard className="h-3.5 w-3.5 shrink-0" />
              Dashboard
            </NavLink>
            <NavLink to={`/projects/${encodeURIComponent(slug)}/sources`} className={navClass}>
              <FolderGit2 className="h-3.5 w-3.5 shrink-0" />
              <span className="flex-1">Sources</span>
              <span className="font-mono text-[11px] text-neutral-400">{sourceCount}</span>
            </NavLink>
            <NavLink to={`/projects/${encodeURIComponent(slug)}/runtime`} className={navClass}>
              <Server className="h-3.5 w-3.5 shrink-0" />
              Runtime
            </NavLink>
            <NavLink to={`/projects/${encodeURIComponent(slug)}/git`} className={navClass}>
              <GitBranch className="h-3.5 w-3.5 shrink-0" />
              Git / Sync
            </NavLink>
            <NavLink to={`/projects/${encodeURIComponent(slug)}/audit`} className={navClass}>
              <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
              Audit &amp; Drift
            </NavLink>
            <NavLink to={`/projects/${encodeURIComponent(slug)}/diagrams`} className={navClass}>
              <PenTool className="h-3.5 w-3.5 shrink-0" />
              Diagrams
            </NavLink>
          </nav>

          <div className="mt-2 flex-1 overflow-y-auto border-t border-neutral-200/70 px-2 py-2.5 dark:border-neutral-800/70">
            <div className="mb-1.5 px-2 text-[11px] font-medium tracking-wider text-neutral-400 uppercase dark:text-neutral-500">
              Files
            </div>
            {treeError ? (
              <p className="px-2 text-xs text-rose-600 dark:text-rose-400">{treeError}</p>
            ) : (
              <FileTree
                nodes={visibleTree}
                slug={slug}
                activePath={activePagePath}
                focused={activePane === "sidebar"}
                onFocus={() => setActivePane("sidebar")}
              />
            )}
          </div>

          {hiddenCount > 0 && (
            <div className="border-t border-neutral-200/80 px-3.5 py-2.5 dark:border-neutral-800/80">
              <label className="flex cursor-pointer items-center gap-2 text-xs text-neutral-500 select-none hover:text-neutral-800 dark:text-neutral-400 dark:hover:text-neutral-200">
                <input
                  type="checkbox"
                  checked={showHidden}
                  onChange={(e) => setShowHidden(e.target.checked)}
                  className="h-3.5 w-3.5 rounded border-neutral-300 accent-neutral-900 dark:border-neutral-700 dark:accent-neutral-100"
                />
                <span>Show hidden</span>
                <span className="ml-auto font-mono text-[11px] text-neutral-400">
                  {hiddenCount}
                </span>
              </label>
            </div>
          )}
        </aside>
      )}

      {/* Main canvas */}
      <main
        ref={mainScrollRef}
        onMouseDownCapture={() => {
          if (!isCodeView) setActivePane("main");
        }}
        className={`${
          isFullBleedMain
            ? "flex min-w-0 flex-1 flex-col overflow-hidden"
            : "min-w-0 flex-1 overflow-y-auto"
        } ${
          !isCodeView && activePane === "main"
            ? "shadow-[inset_0_2px_0_0_#ff9e64]"
            : ""
        }`}
      >
        {isFullBleedMain ? (
          <Outlet context={outletContext} />
        ) : (
          <div className="mx-auto max-w-5xl px-8 py-9 sm:px-12">
            <Outlet context={outletContext} />
          </div>
        )}
      </main>

      {terminalOpen && (
        <AgentTerminalDrawer
          slug={slug}
          projectName={projectName}
          sources={sources}
          activePagePath={activePagePath}
          theme={theme}
          isActivePane={activePane === "terminal"}
          onFocusPane={() => setActivePane("terminal")}
          onClose={() => setTerminalOpen(false)}
          onSessionCountChange={setRunningTerminals}
          onToast={showToast}
        />
      )}

      <WhichKeyPopup prefix={pendingPrefix} />

      {helpOpen && <KeybindingsModal onClose={() => setHelpOpen(false)} />}

      {paletteKind && (
        <CommandPalette
          title={paletteMeta[paletteKind].title}
          placeholder={paletteMeta[paletteKind].placeholder}
          items={paletteItems}
          loading={paletteLoading}
          onQueryChange={paletteKind === "files" && isCodeView ? loadCodeFilesForPalette : undefined}
          onClose={() => setPaletteKind(null)}
        />
      )}

      {toast && (
        <div className="pointer-events-none fixed bottom-5 left-1/2 z-50 -translate-x-1/2 rounded-lg border border-neutral-200 bg-neutral-900 px-3.5 py-2 font-mono text-xs text-white shadow-lg dark:border-neutral-700 dark:bg-neutral-100 dark:text-neutral-950">
          {toast}
        </div>
      )}
    </div>
  );
}
