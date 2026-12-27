import { type ReactNode, type SetStateAction, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Outlet, useLocation, useNavigate, useOutletContext, useParams } from "react-router-dom";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { api, type TreeNode } from "../api";
import {
  AgentTerminalDrawer,
  cachedAgentPanelState,
  loadAgentPanelState,
  saveAgentPanelState,
  type AgentRequest,
} from "../components/AgentTerminalDrawer";
import { CommandPalette, type PaletteItem } from "../components/CommandPalette";
import { KeybindingsModal } from "../components/KeybindingsModal";
import { WhichKeyPopup } from "../components/WhichKeyPopup";
import { CodePanel } from "../components/panels/CodePanel";
import { DiagramsPanel } from "../components/panels/DiagramsPanel";
import { DocsPanel } from "../components/panels/DocsPanel";
import { RuntimePanel } from "../components/panels/RuntimePanel";
import { PhoneAgent } from "../components/phone/PhoneAgent";
import { PhoneBrowse } from "../components/phone/PhoneBrowse";
import { PhoneHeader } from "../components/phone/PhoneHeader";
import { PhoneMore } from "../components/phone/PhoneMore";
import { PhonePicker } from "../components/phone/PhonePicker";
import { PhoneRuntime } from "../components/phone/PhoneRuntime";
import { PhoneTabBar } from "../components/phone/PhoneTabBar";
import { phoneFooterBar } from "../components/phone/styles";
import { CodePickers } from "../components/shell/CodePickers";
import type { ProjectMode } from "../components/shell/ModeSwitch";
import { PROJECT_PAGES } from "../components/shell/ProjectMenu";
import {
  ProjectSidebar,
  SIDEBAR_DEFAULT_WIDTH,
  SIDEBAR_MAX_WIDTH,
  SIDEBAR_MIN_WIDTH,
} from "../components/shell/ProjectSidebar";
import { TopBar, TopBarSlotsContext } from "../components/shell/TopBar";
import {
  dispatchDuskCommand,
  isEditableElement,
  isInsidePromptBox,
  isInsideTerminal,
  matchTerminalEscapeKey,
  subscribeDuskCommands,
  type ActivePane,
} from "../keybindings";
import { useSettings } from "../settings";
import { designAgentPrompt } from "../state/agentPrompts";
import { pageCache } from "../state/pageCache";
import { CodeWorkspaceContext, useCodeWorkspaceState } from "../state/codeWorkspace";
import { FileEditorDialog } from "../components/FileEditorDialog";
import { VSCodeHost } from "../components/VSCodeHost";
import { ReplaceExternalDialog } from "../components/ReplaceExternalDialog";
import { RuntimeWorkspaceContext, useRuntimeWorkspaceState } from "../state/runtimeWorkspace";
import { pageHref, useDocsHistory } from "../state/docsHistory";
import { diagramsHref, drawingName, drawingsIn, isDrawingPath } from "../state/drawings";
import { splitPath } from "../state/paths";
import { usePhoneLayout, useVisibleArea } from "../state/phoneLayout";
import { phoneScreen, usePhoneNavigation, type AgentScreen } from "../state/phoneNav";

const SIDEBAR_WIDTH_KEY = "dusk.docs.sidebar.width";
const SIDEBAR_COLLAPSED_KEY = "dusk.docs.sidebar.collapsed";
const NO_SOURCES: Record<string, string> = {};

const PHONE_LIST_TITLES: Record<ProjectMode, string> = {
  docs: "Docs",
  code: "Code",
  diagrams: "Diagrams",
  runtime: "Runtime",
};

function readStored(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStored(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // ignore
  }
}

function clampSidebarWidth(raw: number): number {
  if (!Number.isFinite(raw) || raw <= 0) return SIDEBAR_DEFAULT_WIDTH;
  return Math.min(SIDEBAR_MAX_WIDTH, Math.max(SIDEBAR_MIN_WIDTH, raw));
}

/** This browser's copy of the side panel width, used only until the server answers. */
function loadSidebarWidth(): number {
  return clampSidebarWidth(Number(readStored(SIDEBAR_WIDTH_KEY)));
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

export interface ProjectOutletContext {
  previousPage: string | null;
  goToPreviousPage: () => void;
  refreshTree: () => void;
  refreshTick: number;
  sources: Record<string, string>;
  activePane: ActivePane;
  setActivePane: (pane: ActivePane) => void;
  /** Opens the agent panel with a prompt filled in, once there is an agent to take it. */
  askAgent: (text: string, toast: string) => void;
  projectName: string;
  /** For a page about one thing: shows that thing's name in the header of a phone. */
  setPhoneTitle: (title: PhoneTitle | null) => void;
}

export interface PhoneTitle {
  title: string;
  subtitle?: string;
}

export function useProjectHistory(): ProjectOutletContext {
  return useOutletContext<ProjectOutletContext>();
}

type PaletteKind = "files" | "projects" | "worktrees" | "repos" | null;

export function ProjectLayout() {
  const { slug = "" } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const { settings, loading: settingsLoading } = useSettings();
  const phone = usePhoneLayout();
  const visibleArea = useVisibleArea(phone);
  // Neovim and VS Code need a keyboard and more room than a phone has
  const codeEditor = phone ? "codemirror" : settings.editor.code_editor;
  const isExternalEditor = codeEditor !== "codemirror";

  const [tree, setTree] = useState<TreeNode[]>([]);
  const [projectName, setProjectName] = useState(slug);
  // Tagged with their project so another project's repositories are never used by mistake
  const [loadedSources, setLoadedSources] = useState<{
    slug: string;
    sources: Record<string, string>;
  }>({ slug, sources: NO_SOURCES });
  const sources = loadedSources.slug === slug ? loadedSources.sources : NO_SOURCES;
  const [searchText, setSearchText] = useState("");
  const [sidebarCollapsed, setSidebarCollapsedState] = useState<boolean>(
    () => readStored(SIDEBAR_COLLAPSED_KEY) === "true"
  );
  const [sidebarWidth, setSidebarWidthState] = useState<number>(loadSidebarWidth);
  // Set once the user changes the side panel, so the server's saved layout no longer applies.
  const sidebarChangedRef = useRef(false);
  const setSidebarCollapsed = useCallback((next: SetStateAction<boolean>) => {
    sidebarChangedRef.current = true;
    setSidebarCollapsedState(next);
  }, []);
  const setSidebarWidth = useCallback((next: SetStateAction<number>) => {
    sidebarChangedRef.current = true;
    setSidebarWidthState(next);
  }, []);
  // Open or closed is kept on the server for all projects, so the panel stays as it was
  // after opening Settings, switching project, or reloading.
  const [terminalOpen, setTerminalOpen] = useState(() => cachedAgentPanelState()?.open ?? false);
  const panelStateReadyRef = useRef(cachedAgentPanelState() !== null);
  useEffect(() => {
    if (panelStateReadyRef.current) return;
    let active = true;
    loadAgentPanelState().then((state) => {
      if (!active) return;
      panelStateReadyRef.current = true;
      setTerminalOpen(state.open);
    });
    return () => {
      active = false;
    };
  }, []);
  useEffect(() => {
    if (panelStateReadyRef.current) saveAgentPanelState({ open: terminalOpen });
  }, [terminalOpen]);
  const [runningTerminals, setRunningTerminals] = useState(0);
  const [treeError, setTreeError] = useState<string | null>(null);

  const [activePane, setActivePane] = useState<ActivePane>("main");
  const [pendingPrefix, setPendingPrefix] = useState<string | null>(null);
  const [helpOpen, setHelpOpen] = useState(false);
  const [paletteKind, setPaletteKind] = useState<PaletteKind>(null);
  const [paletteItems, setPaletteItems] = useState<PaletteItem[]>([]);
  const [paletteLoading, setPaletteLoading] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const [locationSlot, setLocationSlot] = useState<HTMLElement | null>(null);
  const [actionsSlot, setActionsSlot] = useState<HTMLElement | null>(null);
  const [phoneHeaderSlot, setPhoneHeaderSlot] = useState<HTMLElement | null>(null);
  const [phoneFooterSlot, setPhoneFooterSlot] = useState<HTMLElement | null>(null);
  const topBarSlots = useMemo(
    () => ({
      location: locationSlot,
      actions: actionsSlot,
      phoneHeader: phoneHeaderSlot,
      phoneFooter: phoneFooterSlot,
    }),
    [locationSlot, actionsSlot, phoneHeaderSlot, phoneFooterSlot]
  );
  const [pageTitle, setPageTitle] = useState<PhoneTitle | null>(null);

  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const mainScrollRef = useRef<HTMLElement | null>(null);
  const prefixTimerRef = useRef<number | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  const [treeTick, setTreeTick] = useState(0);
  const [projectTick, setProjectTick] = useState(0);
  // Reload everything the layout shows, after an action that may also change the project itself
  const refreshTree = useCallback(() => {
    pageCache.invalidate(slug);
    setTreeTick((t) => t + 1);
    setProjectTick((t) => t + 1);
  }, [slug]);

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
    // "ready" also arrives after a reconnect, when changes may have been missed
    const onRevision = (event: MessageEvent<string>) => {
      const { revision } = JSON.parse(event.data) as { revision: string };
      if (pageCache.syncRevision(slug, revision)) setTreeTick((t) => t + 1);
    };
    es.addEventListener("ready", onRevision);
    es.addEventListener("change", onRevision);
    return () => es.close();
  }, [slug]);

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
    api
      .tree(slug)
      .then((res) => {
        if (active) setTree(res.tree);
      })
      .catch((err: Error) => {
        if (active) setTreeError(err.message);
      });
    return () => {
      active = false;
    };
  }, [slug, treeTick]);

  // Separate from the tree: docs change often, the project name and repositories rarely
  useEffect(() => {
    let active = true;
    api
      .project(slug)
      .then(({ project }) => {
        if (!active) return;
        setProjectName(project.name);
        setLoadedSources({ slug, sources: project.sources || {} });
      })
      .catch((err: Error) => {
        if (active) setTreeError(err.message);
      });
    return () => {
      active = false;
    };
  }, [slug, projectTick]);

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

  // Back and forward through Docs pages, kept on the server for each project. A drawing's
  // address only redirects to Diagrams mode, so it is no Docs page.
  const docsHistory = useDocsHistory(slug, isDrawingPath(activePagePath) ? null : activePagePath);
  const previousPage = docsHistory.previousPage;
  const nextPage = docsHistory.nextPage;
  const goToPreviousPage = docsHistory.goBack;
  const goToNextPage = docsHistory.goForward;

  const isCodeView = useMemo(
    () => /^\/projects\/[^/]+\/code(?:\/|$)/.test(location.pathname),
    [location.pathname]
  );

  const isRuntimeView = useMemo(
    () => /^\/projects\/[^/]+\/runtime(?:\/|$)/.test(location.pathname),
    [location.pathname]
  );

  const isDiagramsView = useMemo(
    () => /^\/projects\/[^/]+\/diagrams(?:\/|$)/.test(location.pathname),
    [location.pathname]
  );
  // The drawing Diagrams mode shows, if one is open
  const activeDrawing = useMemo(() => {
    const match = location.pathname.match(/^\/projects\/[^/]+\/diagrams\/(.+?)\/?$/);
    return match ? match[1].split("/").map(decodeURIComponent).join("/") : null;
  }, [location.pathname]);

  const projectBase = `/projects/${encodeURIComponent(slug)}`;
  // On a phone, the terminal of an autonomous agent fills its page
  const isPhoneAgentPage = phone && location.pathname.startsWith(`${projectBase}/agents/`);
  const isFullBleedMain =
    Boolean(activeDrawing) || isCodeView || isRuntimeView || isPhoneAgentPage;

  const projectPage = PROJECT_PAGES.find((page) =>
    `${location.pathname}/`.startsWith(`${projectBase}/${page.path}/`)
  );

  const projectPath = location.pathname.slice(projectBase.length).replace(/^\/+|\/+$/g, "");
  const screen = useMemo(() => phoneScreen(projectPath), [projectPath]);
  const { goTo, goBack, selectTab } = usePhoneNavigation(projectBase, projectPath, screen);

  // Shared pages (Dashboard, Sources, …) belong to no mode, so they keep the last one,
  // which is kept on the server for each project.
  const [lastMode, setLastMode] = useState<{ slug: string; mode: ProjectMode }>(() => ({
    slug,
    mode: "docs",
  }));
  // The project's own address only redirects to where it was left, so it has no mode
  const isProjectIndex = location.pathname.replace(/\/+$/, "") === projectBase;
  const routeMode: ProjectMode | null = isCodeView
    ? "code"
    : isRuntimeView
      ? "runtime"
      : isDiagramsView
        ? "diagrams"
        : screen.view === "browse"
        ? screen.mode
        : screen.view !== "page" || projectPage || isProjectIndex || isDrawingPath(activePagePath)
        ? null
        : "docs";
  const mode = routeMode ?? (lastMode.slug === slug ? lastMode.mode : "docs");
  // Neovim and VS Code have their own file browser, so the Code view only has a side panel for CodeMirror
  const hasSidebar = mode !== "code" || (!settingsLoading && !isExternalEditor);
  const savedModeRef = useRef<{ slug: string; mode: string | null } | null>(null);
  useEffect(() => {
    if (!slug || routeMode) return;
    // On a shared page, show the mode the project was last in
    let active = true;
    api
      .projectState(slug)
      .then((state) => {
        if (!active) return;
        savedModeRef.current = { slug, mode: state.mode };
        if (state.mode) {
          setLastMode({ slug, mode: state.mode });
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [slug, routeMode]);
  useEffect(() => {
    if (!routeMode) return;
    setLastMode({ slug, mode: routeMode });
    const saved = savedModeRef.current;
    if (saved && saved.slug === slug && saved.mode === routeMode) return;
    savedModeRef.current = { slug, mode: routeMode };
    api.saveProjectState(slug, { mode: routeMode }).catch(() => {
      // the next mode change saves again
    });
  }, [slug, routeMode]);

  const docsTargetHref = pageHref(slug, docsHistory.currentPage || "systems/overview.md");
  const codeTargetHref = `${projectBase}/code`;
  const runtimeTargetHref = `${projectBase}/runtime`;
  const diagramsTargetHref = diagramsHref(slug);

  const showCodePage = useCallback(() => {
    if (!isCodeView) navigate(codeTargetHref);
  }, [isCodeView, navigate, codeTargetHref]);
  const showRuntimePage = useCallback(() => {
    if (!isRuntimeView) navigate(runtimeTargetHref);
  }, [isRuntimeView, navigate, runtimeTargetHref]);
  const showDiagramsPage = useCallback(() => {
    if (!isDiagramsView) navigate(diagramsTargetHref);
  }, [isDiagramsView, navigate, diagramsTargetHref]);

  const code = useCodeWorkspaceState({
    slug,
    sources,
    enabled: mode === "code",
    isExternalEditor,
    onOpenFile: showCodePage,
  });
  const runtime = useRuntimeWorkspaceState({
    slug,
    enabled: mode === "runtime" || (phone && screen.view === "more"),
  });

  // The side panel's width and collapsed state are kept on the server for every address
  // Dusk is opened on; this browser keeps a copy only to draw the first frame. A change made
  // before the server answers wins over the server's.
  const [sidebarLoaded, setSidebarLoaded] = useState(false);
  const sidebarServerRef = useRef<{ width?: number; collapsed?: boolean }>({});
  useEffect(() => {
    let cancelled = false;
    api
      .uiState()
      .then((res) => {
        if (cancelled) return;
        const saved = res.side_panel ?? {};
        sidebarServerRef.current = saved;
        if (!sidebarChangedRef.current) {
          if (typeof saved.width === "number") setSidebarWidthState(clampSidebarWidth(saved.width));
          if (typeof saved.collapsed === "boolean") setSidebarCollapsedState(saved.collapsed);
        }
        setSidebarLoaded(true);
      })
      .catch(() => {
        // offline: keep this browser's copy and do not save
      });
    return () => {
      cancelled = true;
    };
  }, []);
  useEffect(() => {
    writeStored(SIDEBAR_COLLAPSED_KEY, String(sidebarCollapsed));
  }, [sidebarCollapsed]);
  useEffect(() => {
    writeStored(SIDEBAR_WIDTH_KEY, String(Math.round(sidebarWidth)));
  }, [sidebarWidth]);
  // Saved shortly after the last change, so dragging the edge sends one request.
  useEffect(() => {
    if (!sidebarLoaded) return;
    const next = { width: Math.round(sidebarWidth), collapsed: sidebarCollapsed };
    const server = sidebarServerRef.current;
    if (server.width === next.width && server.collapsed === next.collapsed) return;
    const timer = window.setTimeout(() => {
      sidebarServerRef.current = next;
      api.saveUiState("side_panel", next).catch(() => {
        // the next change saves again
      });
    }, 400);
    return () => window.clearTimeout(timer);
  }, [sidebarLoaded, sidebarWidth, sidebarCollapsed]);

  // A phone shows the agent as a screen of its own. It must not open the panel, because that
  // is saved for the user's computer too.
  const showAgent = useCallback(() => {
    if (phone) {
      selectTab("agent");
      return;
    }
    setTerminalOpen(true);
    setActivePane("terminal");
  }, [phone, selectTab]);

  // Turning an iPad, or widening its window, can leave a phone screen open in the wide layout
  useEffect(() => {
    if (phone || screen.view === "page") return;
    if (screen.view === "agent") setTerminalOpen(true);
    const target =
      screen.view === "browse"
        ? {
            docs: docsTargetHref,
            code: codeTargetHref,
            runtime: runtimeTargetHref,
            diagrams: diagramsTargetHref,
          }[screen.mode]
        : projectBase;
    navigate(target, { replace: true });
  }, [
    phone,
    screen,
    navigate,
    projectBase,
    docsTargetHref,
    codeTargetHref,
    runtimeTargetHref,
    diagramsTargetHref,
  ]);

  // Focus pane helper (blurs xterm cleanly when leaving terminal, focuses xterm when entering)
  const focusPane = useCallback(
    (target: ActivePane) => {
      if (target === "terminal") {
        showAgent();
        window.setTimeout(() => dispatchDuskCommand({ type: "terminal:focus" }), 40);
        return;
      }
      if (target === "sidebar") {
        if (!hasSidebar) return;
        if (phone) {
          goTo(`browse/${mode}`);
          return;
        }
        setSidebarCollapsed(false);
      }
      if (document.activeElement instanceof HTMLElement && isInsideTerminal(document.activeElement)) {
        document.activeElement.blur();
      }
      setActivePane(target);
    },
    [hasSidebar, setSidebarCollapsed, showAgent, phone, goTo, mode]
  );

  const toggleSidebar = useCallback(() => {
    if (!hasSidebar || phone) return;
    setSidebarCollapsed((prev) => {
      const next = !prev;
      if (next && activePane === "sidebar") {
        setActivePane("main");
      }
      return next;
    });
  }, [activePane, hasSidebar, setSidebarCollapsed, phone]);

  const movePane = useCallback(
    (dir: "left" | "right") => {
      const order: ActivePane[] = ["main"];
      if (hasSidebar) order.unshift("sidebar");
      if (terminalOpen) order.push("terminal");
      const idx = order.indexOf(activePane);
      const nextIdx = Math.max(0, Math.min(order.length - 1, idx + (dir === "right" ? 1 : -1)));
      focusPane(order[nextIdx]);
    },
    [terminalOpen, hasSidebar, activePane, focusPane]
  );

  // If terminal closes while focused, return focus to main pane
  useEffect(() => {
    if (!terminalOpen && activePane === "terminal") {
      setActivePane("main");
    }
  }, [terminalOpen, activePane]);

  useEffect(() => {
    if (!hasSidebar && activePane === "sidebar") setActivePane("main");
  }, [hasSidebar, activePane]);

  // Whatever had the keyboard before the palette opened, such as Neovim, gets it back
  const paletteReturnRef = useRef<Element | null>(null);
  const closePalette = useCallback(() => {
    setPaletteKind(null);
    window.setTimeout(() => {
      const previous = paletteReturnRef.current;
      paletteReturnRef.current = null;
      if (document.activeElement === document.body && previous instanceof HTMLElement) {
        previous.focus();
      }
    }, 0);
  }, []);

  // Populate CommandPalette items whenever opened
  const { selectedRepo: codeRepo, worktreeParam: codeWorktree, openFile: openCodeFile } = code;
  // On a phone the list of files is a screen of its own, and stays open for the new choice
  const showsCode = isCodeView || (screen.view === "browse" && screen.mode === "code");
  // Counts file searches, so a slow reply to an older one never replaces the newest results
  const paletteSearchRef = useRef(0);
  const loadCodeFilesForPalette = useCallback(
    (query: string) => {
      const search = ++paletteSearchRef.current;
      const isNewest = () => search === paletteSearchRef.current;
      const repo = codeRepo || Object.keys(sources)[0];
      if (!repo) {
        setPaletteItems([]);
        setPaletteLoading(false);
        return;
      }
      setPaletteLoading(true);
      api
        .sourceFiles(slug, repo, query, 120, codeWorktree)
        .then((res) => {
          if (!isNewest()) return;
          setPaletteItems(
            res.files.map((f) => ({
              id: f.path,
              title: f.name,
              subtitle: f.path,
              badge: f.language,
              icon: "code",
              onSelect: () => {
                openCodeFile(f.path);
                setActivePane("main");
              },
            }))
          );
        })
        .catch(() => {
          if (isNewest()) setPaletteItems([]);
        })
        .finally(() => {
          if (isNewest()) setPaletteLoading(false);
        });
    },
    [slug, sources, codeRepo, codeWorktree, openCodeFile]
  );

  useEffect(() => {
    // The palette itself searches repository files, when it opens and as the user types
    if (paletteKind === "files" && mode === "code") return;
    paletteSearchRef.current += 1;
    if (!paletteKind) return;
    if (paletteKind === "files") {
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
              current: p.slug === slug,
              onSelect: () => {
                navigate(`/projects/${encodeURIComponent(p.slug)}`);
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
                badge: wt.is_runtime_active ? "running" : wt.is_main ? "main" : wt.head || wt.name,
                icon: "worktree",
                current: repoName === codeRepo && wt.path === codeWorktree,
                onSelect: () => {
                  if (!showsCode) navigate(codeTargetHref);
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
          current: name === codeRepo,
          onSelect: () => {
            if (!showsCode) navigate(codeTargetHref);
            window.setTimeout(() => {
              dispatchDuskCommand({ type: "code:select-repo", repo: name });
            }, 40);
          },
        }))
      );
      setPaletteLoading(false);
    }
  }, [
    paletteKind,
    mode,
    showsCode,
    tree,
    slug,
    sources,
    navigate,
    codeTargetHref,
    codeRepo,
    codeWorktree,
  ]);

  const [agentRequest, setAgentRequest] = useState<AgentRequest | null>(null);
  const askAgent = useCallback(
    (text: string, toast: string) => {
      setAgentRequest({ text, toast });
      showAgent();
    },
    [showAgent]
  );
  const clearAgentRequest = useCallback(() => setAgentRequest(null), []);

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
        case "pane:resize":
          if (activePane !== "sidebar") {
            dispatchDuskCommand({ type: "terminal:resize", delta: cmd.delta });
          } else if (!sidebarCollapsed) {
            setSidebarWidth((w) => {
              const max = Math.min(
                SIDEBAR_MAX_WIDTH,
                Math.max(SIDEBAR_MIN_WIDTH, window.innerWidth - 360)
              );
              return Math.min(max, Math.max(SIDEBAR_MIN_WIDTH, w + cmd.delta));
            });
          }
          break;
        case "sidebar:toggle":
          toggleSidebar();
          break;
        case "mode:docs":
          navigate(docsTargetHref);
          break;
        case "mode:code":
          showCodePage();
          if (cmd.tab && isExternalEditor) showToast("The Changes list is only available with CodeMirror");
          else if (cmd.tab) focusPane("sidebar");
          break;
        case "mode:runtime":
          showRuntimePage();
          break;
        case "mode:diagrams":
          showDiagramsPage();
          break;
        case "nav:back":
          goToPreviousPage();
          break;
        case "nav:forward":
          goToNextPage();
          break;
        case "nav:settings":
          navigate("/settings");
          break;
        case "nav:vault":
          navigate(`/projects/${encodeURIComponent(slug)}/${cmd.view}`);
          setActivePane("main");
          break;
        case "nav:search":
          if (!hasSidebar) {
            dispatchDuskCommand({ type: "palette:open", kind: "files" });
            break;
          }
          focusPane("sidebar");
          window.setTimeout(() => searchInputRef.current?.focus(), 20);
          break;
        case "palette:open":
          paletteReturnRef.current = document.activeElement;
          setPaletteKind(cmd.kind);
          break;
        case "help:toggle":
          setHelpOpen((o) => !o);
          break;
        case "copy:path": {
          const path = mode === "code" ? code.activePath : activePagePath;
          if (path) {
            navigator.clipboard?.writeText(path).catch(() => {});
            showToast(`Copied: ${path}`);
          } else {
            showToast("No active file to copy");
          }
          break;
        }
        case "terminal:toggle":
          if (phone) {
            showAgent();
            break;
          }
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
          if (phone) goTo("agent/new");
          else if (!terminalOpen) showAgent();
          break;
        case "terminal:send":
          // The agent panel takes these itself
          if (phone) askAgent(cmd.text, cmd.toast ?? "Added to the prompt");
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
    showCodePage,
    showRuntimePage,
    isCodeView,
    mode,
    code.activePath,
    goToPreviousPage,
    slug,
    activePagePath,
    showToast,
    terminalOpen,
    activePane,
    sidebarCollapsed,
    toggleSidebar,
    hasSidebar,
    isExternalEditor,
    phone,
    showAgent,
    askAgent,
    goTo,
  ]);

  // Closing the panel or changing project drops a prompt that is still waiting for an agent
  useEffect(() => clearAgentRequest, [slug, clearAgentRequest]);
  const agentShown = phone ? screen.view === "agent" : terminalOpen;
  useEffect(() => {
    if (!agentShown) clearAgentRequest();
  }, [agentShown, clearAgentRequest]);

  // Global keyboard listener (Neovim Space leader + tmux Ctrl+b prefix + Alt escape hatches)
  useEffect(() => {
    const sendAgentPrompt = (text: string, toastMsg: string) => {
      if (!phone && !terminalOpen) {
        showAgent();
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

      // Cmd+\ toggles the side panel. Ctrl+\ does too, except in a terminal, where Neovim uses it.
      if (
        (e.metaKey || (e.ctrlKey && !isInsideTerminal(document.activeElement))) &&
        !e.altKey &&
        e.key === "\\"
      ) {
        e.preventDefault();
        clearPrefix();
        dispatchDuskCommand({ type: "sidebar:toggle" });
        return;
      }

      // When a modal or palette is open, let it own the keyboard. It may already have closed
      // while handling this key, so also skip keys it marked as handled.
      if (helpOpen || paletteKind || e.defaultPrevented) return;

      // Alt+h/l/z/n/1..9/[/]/-/= work everywhere (inside the terminal XtermPane handles them),
      // except that text fields keep the symbols macOS types with Option+[ ] - =. The prompt box
      // still switches tabs.
      const termEsc = matchTerminalEscapeKey(e);
      const typesSymbol =
        isEditableElement(document.activeElement) &&
        (termEsc?.type === "pane:resize" ||
          (termEsc?.type === "terminal:cycle" && !isInsidePromptBox(document.activeElement)));
      if (termEsc && !typesSymbol) {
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
          else if (k === "r") dispatchDuskCommand({ type: "mode:runtime" });
          else if (k === "x") dispatchDuskCommand({ type: "mode:diagrams" });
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
            else dispatchDuskCommand({ type: "mode:diagrams" });
          }
          return;
        }

        if (pendingPrefix === "Space a") {
          clearPrefix();
          if (k === "a") {
            const path = mode === "code" ? code.activePath : activePagePath;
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
          } else if (k === "n") {
            askAgent(designAgentPrompt(slug), "Inserted Design an agent prompt");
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
        return;
      }
      if (!isCodeView && e.key === "L") {
        e.preventDefault();
        dispatchDuskCommand({ type: "nav:forward" });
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
    mode,
    code.activePath,
    navigate,
    codeTargetHref,
    activePagePath,
    slug,
    projectName,
    terminalOpen,
    showToast,
    askAgent,
    phone,
    showAgent,
  ]);

  const [drawingFilter, setDrawingFilter] = useState("");

  const outletContext = useMemo<ProjectOutletContext>(
    () => ({
      previousPage,
      goToPreviousPage,
      refreshTree,
      refreshTick: treeTick,
      sources,
      activePane,
      setActivePane,
      askAgent,
      projectName,
      setPhoneTitle: setPageTitle,
    }),
    [
      previousPage,
      goToPreviousPage,
      refreshTree,
      treeTick,
      sources,
      activePane,
      askAgent,
      projectName,
    ]
  );

  const search = {
    diagrams: {
      value: drawingFilter,
      placeholder: "Filter drawings… (/)",
      onChange: setDrawingFilter,
      onSubmit: () => {
        const query = drawingFilter.trim().toLowerCase();
        const first = drawingsIn(tree).find((path) => path.toLowerCase().includes(query));
        if (first) navigate(diagramsHref(slug, first));
        searchInputRef.current?.blur();
      },
    },
    docs: {
      value: searchText,
      placeholder: "Search docs… (/)",
      onChange: setSearchText,
      onSubmit: () => {
        const trimmed = searchText.trim();
        if (!trimmed) return;
        navigate(`${projectBase}/search?q=${encodeURIComponent(trimmed)}`);
        searchInputRef.current?.blur();
        setActivePane("main");
      },
    },
    code: {
      value: code.filter,
      placeholder: "Find files… (/)",
      onChange: code.setFilter,
      onSubmit: () => {
        const first = code.searchResults?.[0];
        if (first) openCodeFile(first.path);
        searchInputRef.current?.blur();
      },
    },
    runtime: {
      value: runtime.filter,
      placeholder: "Filter services… (/)",
      onChange: runtime.setFilter,
      onSubmit: () => searchInputRef.current?.blur(),
    },
  }[mode];

  const focusSidebar = useCallback(() => setActivePane("sidebar"), []);

  const topBarLocation = activePagePath ? (
    <>
      {previousPage && (
        <button
          type="button"
          onClick={goToPreviousPage}
          title={`Back to ${previousPage} (H)`}
          aria-label="Back to previous page"
          className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
        </button>
      )}
      {nextPage && (
        <button
          type="button"
          onClick={goToNextPage}
          title={`Forward to ${nextPage} (L)`}
          aria-label="Forward to next page"
          className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
        >
          <ArrowRight className="h-3.5 w-3.5" />
        </button>
      )}
      <span
        title={activePagePath}
        className="truncate font-mono text-xs text-neutral-700 dark:text-neutral-300"
      >
        {activePagePath}
      </span>
    </>
  ) : isCodeView ? (
    <CodePickers />
  ) : isRuntimeView ? (
    <span className="shrink-0 text-xs font-medium text-neutral-900 dark:text-neutral-100">
      Runtime
    </span>
  ) : isDiagramsView ? null : (
    <span className="truncate text-xs text-neutral-700 dark:text-neutral-300">
      {projectPage?.label || "Search"}
    </span>
  );

  const paletteMeta: Record<Exclude<PaletteKind, null>, { title: string; placeholder: string }> = {
    files: {
      title: mode === "code" ? "Repo Files" : "Vault Pages",
      placeholder: mode === "code" ? "Find file in repository…" : "Find page in vault…",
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

  const modePanel = (
    <>
      {mode === "docs" && (
        <DocsPanel
          slug={slug}
          tree={tree}
          error={treeError}
          activePath={activePagePath}
          focused={activePane === "sidebar"}
          onFocus={focusSidebar}
        />
      )}
      {mode === "code" && (
        <CodePanel slug={slug} focused={activePane === "sidebar"} />
      )}
      {mode === "diagrams" && (
        <DiagramsPanel
          slug={slug}
          tree={tree}
          activePath={activeDrawing}
          filter={drawingFilter}
          onCreated={refreshTree}
        />
      )}
      {mode === "runtime" && (
        <RuntimePanel
          focused={activePane === "sidebar"}
          showError={!isRuntimeView}
          onOpenLog={showRuntimePage}
        />
      )}
    </>
  );

  const showAgentScreen = useCallback(
    (next: AgentScreen, options?: { replace?: boolean }) =>
      goTo(next === "list" ? "agent" : `agent/${next}`, options),
    [goTo]
  );

  const phoneHeaderActions = (
    <div ref={setPhoneHeaderSlot} className="flex shrink-0 items-center empty:hidden" />
  );
  let phoneContent: ReactNode = null;
  if (phone && screen.view === "agent") {
    phoneContent = (
      <PhoneAgent
        slug={slug}
        projectName={projectName}
        sources={sources}
        screen={screen.screen}
        onShow={showAgentScreen}
        onBack={goBack}
        onSessionCountChange={setRunningTerminals}
        onToast={showToast}
        request={agentRequest}
        onRequestDone={clearAgentRequest}
      />
    );
  } else if (phone && screen.view === "browse" && screen.mode === "runtime") {
    phoneContent = (
      <PhoneRuntime projectName={projectName} onBack={goBack} onOpenLog={showRuntimePage} />
    );
  } else if (phone && screen.view === "browse") {
    phoneContent = (
      <PhoneBrowse
        key={screen.mode}
        title={PHONE_LIST_TITLES[screen.mode]}
        subtitle={projectName}
        onBack={screen.parent === null ? undefined : goBack}
        search={{ ...search, placeholder: search.placeholder.replace(" (/)", "") }}
        pickers={screen.mode === "code" && sourceCount > 0 ? <CodePickers /> : undefined}
        actions={phoneHeaderActions}
      >
        {modePanel}
      </PhoneBrowse>
    );
  } else if (phone && screen.view === "more") {
    phoneContent = (
      <PhoneMore
        projectName={projectName}
        base={projectBase}
        sourceCount={sourceCount}
        servicesUp={runtime.status?.services.filter((svc) => svc.state === "up").length ?? 0}
        onSwitchProject={() => dispatchDuskCommand({ type: "palette:open", kind: "projects" })}
      />
    );
  }

  const phoneTitle = (): PhoneTitle => {
    if (pageTitle) return pageTitle;
    if (activePagePath) {
      const { name, folder } = splitPath(activePagePath.replace(/\.md$/, ""));
      return { title: name, subtitle: folder };
    }
    if (isCodeView && code.activePath) {
      const { name, folder } = splitPath(code.activePath);
      const change = code.activeChange;
      const lines = change && [
        change.additions > 0 && `+${change.additions}`,
        change.deletions > 0 && `−${change.deletions}`,
      ];
      const state = lines ? lines.filter(Boolean).join(" ") : "read-only";
      return { title: name, subtitle: [folder, state].filter(Boolean).join(" · ") };
    }
    if (isCodeView) return { title: "Code" };
    if (isDiagramsView && activeDrawing) {
      return { title: drawingName(activeDrawing), subtitle: splitPath(activeDrawing).folder };
    }
    if (isDiagramsView) return { title: "All drawings" };
    if (isRuntimeView) return { title: runtime.selectedLog || "Log", subtitle: "Runtime log" };
    return { title: projectPage?.label ?? "Search", subtitle: projectName };
  };

  // Their room goes to what the user types in, the Start button, or, on a phone held sideways, to
  // a terminal, code, a log or a drawing
  const isHeldSideways = visibleArea !== null && visibleArea.height < 450;
  const hidesPhoneTabs =
    visibleArea?.keyboardOpen ||
    projectPath === "agent/new" ||
    (isHeldSideways && (projectPath === "agent/session" || isFullBleedMain));

  const fillsMain = isFullBleedMain || phoneContent !== null;

  // Finding a file by name starts with a keyboard shortcut, so it keeps the palette made for one
  const usesPhonePicker = phone && paletteKind !== "files";

  return (
    <CodeWorkspaceContext.Provider value={code}>
      <RuntimeWorkspaceContext.Provider value={runtime}>
        <TopBarSlotsContext.Provider value={topBarSlots}>
          <div
            data-phone={phone || undefined}
            style={visibleArea ? { top: visibleArea.top, height: visibleArea.height } : undefined}
            className={`flex flex-col overflow-hidden bg-white text-neutral-900 dark:bg-neutral-950 dark:text-neutral-100 ${
              phone ? "fixed inset-x-0 top-0 h-dvh" : "h-screen"
            }`}
          >
            {phone ? (
              !phoneContent && (
                <div className="shrink-0">
                  <PhoneHeader {...phoneTitle()} onBack={goBack}>
                    {phoneHeaderActions}
                  </PhoneHeader>
                  <div
                    ref={setActionsSlot}
                    className="flex items-center gap-2 overflow-x-auto border-b border-neutral-200 px-3 py-2 empty:hidden dark:border-neutral-800"
                  />
                </div>
              )
            ) : (
              <TopBar
                slug={slug}
                projectName={projectName}
                sourceCount={sourceCount}
                mode={mode}
                modeHrefs={{
                  docs: docsTargetHref,
                  code: codeTargetHref,
                  runtime: runtimeTargetHref,
                  diagrams: diagramsTargetHref,
                }}
                location={topBarLocation}
                hasSidebar={hasSidebar}
                sidebarCollapsed={sidebarCollapsed}
                showFindFile={isCodeView && sourceCount > 0 && (!hasSidebar || sidebarCollapsed)}
                terminalOpen={terminalOpen}
                runningTerminals={runningTerminals}
                onLocationSlot={setLocationSlot}
                onActionsSlot={setActionsSlot}
              />
            )}

            <div className="flex min-h-0 flex-1">
              {!phone && hasSidebar && !sidebarCollapsed && (
                <ProjectSidebar
                  width={sidebarWidth}
                  onWidthChange={setSidebarWidth}
                  focused={activePane === "sidebar"}
                  onFocus={focusSidebar}
                  search={search}
                  searchInputRef={searchInputRef}
                >
                  {modePanel}
                </ProjectSidebar>
              )}

              <main
                ref={mainScrollRef}
                onMouseDownCapture={() => setActivePane("main")}
                className={`min-w-0 flex-1 ${
                  fillsMain ? "flex flex-col overflow-hidden" : "overflow-y-auto"
                } ${
                  phone
                    ? ""
                    : `border-t-2 ${activePane === "main" ? "border-t-[#ff9e64]" : "border-t-transparent"}`
                }`}
              >
                {phoneContent}
                {isFullBleedMain ? (
                  <Outlet context={outletContext} />
                ) : (
                  <div
                    className={
                      phoneContent
                        ? "hidden"
                        : `mx-auto max-w-5xl ${phone ? "px-4 py-5" : "px-8 py-9 sm:px-12"}`
                    }
                  >
                    <Outlet context={outletContext} />
                  </div>
                )}
                {codeEditor === "vscode" && (
                  <VSCodeHost
                    key={slug}
                    slug={slug}
                    visible={isCodeView && code.ready}
                    activePane={activePane}
                    onProblem={showToast}
                  />
                )}
              </main>

              {!phone && terminalOpen && (
                <AgentTerminalDrawer
                  slug={slug}
                  projectName={projectName}
                  sources={sources}
                  activePagePath={activePagePath}
                  isActivePane={activePane === "terminal"}
                  onFocusPane={() => setActivePane("terminal")}
                  onClose={() => setTerminalOpen(false)}
                  onSessionCountChange={setRunningTerminals}
                  onToast={showToast}
                  request={agentRequest}
                  onRequestDone={clearAgentRequest}
                />
              )}
            </div>

            {phone && (
              <div ref={setPhoneFooterSlot} className={`${phoneFooterBar} empty:hidden`} />
            )}
            {phone && !hidesPhoneTabs && (
              <PhoneTabBar
                current={screen.tab}
                agentsRunning={runningTerminals > 0}
                onSelect={selectTab}
              />
            )}

            <WhichKeyPopup prefix={pendingPrefix} />

            {helpOpen && <KeybindingsModal onClose={() => setHelpOpen(false)} />}
            {runtime.question && (
              <ReplaceExternalDialog question={runtime.question} onAnswer={runtime.answerQuestion} />
            )}
            {runtime.edited && (
              <FileEditorDialog
                file={runtime.edited.file}
                language={runtime.edited.kind === "env" ? "shell" : "yaml"}
                note={
                  runtime.edited.kind === "env"
                    ? "Shared by every worktree. Restart a service to use the changes."
                    : "Changes apply the next time a service starts."
                }
                onSave={runtime.saveFile}
                onReload={runtime.reloadFile}
                onClose={runtime.closeFile}
              />
            )}

            {paletteKind && usesPhonePicker && (
              <PhonePicker
                title={paletteMeta[paletteKind].title}
                placeholder={paletteMeta[paletteKind].placeholder}
                items={paletteItems}
                loading={paletteLoading}
                onClose={closePalette}
              />
            )}
            {paletteKind && !usesPhonePicker && (
              <CommandPalette
                title={paletteMeta[paletteKind].title}
                placeholder={paletteMeta[paletteKind].placeholder}
                items={paletteItems}
                loading={paletteLoading}
                onQueryChange={paletteKind === "files" && mode === "code" ? loadCodeFilesForPalette : undefined}
                onClose={closePalette}
              />
            )}

            {toast && (
              <div
                className={`pointer-events-none fixed left-1/2 z-50 -translate-x-1/2 ${phone ? "top-16 max-w-[90vw] truncate" : "bottom-5"} rounded-lg border border-neutral-200 bg-neutral-900 px-3.5 py-2 font-mono text-xs text-white shadow-lg dark:border-neutral-700 dark:bg-solid dark:text-neutral-950`}
              >
                {toast}
              </div>
            )}
          </div>
        </TopBarSlotsContext.Provider>
      </RuntimeWorkspaceContext.Provider>
    </CodeWorkspaceContext.Provider>
  );
}
