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
  FolderGit2,
  GitBranch,
  LayoutDashboard,
  Moon,
  PenTool,
  Search,
  ShieldCheck,
  Sun,
  Terminal,
} from "lucide-react";
import { api, type TreeNode } from "../api";
import { AgentTerminalDrawer } from "../components/AgentTerminalDrawer";
import { FileTree } from "../components/FileTree";
import { useTheme } from "../theme";

const HIDDEN_ROOT_NAMES = new Set([
  "_meta",
  "Home.md",
  "AGENTS.md",
  "CLAUDE.md",
  "README.md",
]);

function isVaultMetaNode(node: TreeNode): boolean {
  return HIDDEN_ROOT_NAMES.has(node.name);
}

export interface ProjectOutletContext {
  previousPage: string | null;
  goToPreviousPage: () => void;
  refreshTree: () => void;
  refreshTick: number;
}

export function useProjectHistory(): ProjectOutletContext {
  return useOutletContext<ProjectOutletContext>();
}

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
  const [terminalOpen, setTerminalOpen] = useState(false);
  const [runningTerminals, setRunningTerminals] = useState(0);
  const [treeError, setTreeError] = useState<string | null>(null);
  const [pageHistory, setPageHistory] = useState<string[]>([]);
  const poppingRef = useRef(false);

  const [treeTick, setTreeTick] = useState(0);
  const refreshTree = useCallback(() => setTreeTick((t) => t + 1), []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "j") {
        e.preventDefault();
        setTerminalOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Live vault watcher: auto-refresh sidebar tree & currently open docs when files change on disk
  useEffect(() => {
    if (!slug) return;
    const es = new EventSource(`/api/projects/${encodeURIComponent(slug)}/watch`);
    const onChange = () => {
      refreshTree();
    };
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
      .catch(() => {
        // ignore
      });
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

  const outletContext = useMemo<ProjectOutletContext>(
    () => ({ previousPage, goToPreviousPage, refreshTree, refreshTick: treeTick }),
    [previousPage, goToPreviousPage, refreshTree, treeTick]
  );

  const isExcalidrawPage = Boolean(
    activePagePath &&
      (activePagePath.endsWith(".excalidraw.md") || activePagePath.endsWith(".excalidraw"))
  );

  const visibleTree = useMemo(
    () => (showHidden ? tree : tree.filter((node) => !isVaultMetaNode(node))),
    [tree, showHidden]
  );

  const hiddenCount = useMemo(
    () => tree.filter(isVaultMetaNode).length,
    [tree]
  );

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = searchText.trim();
    if (!trimmed) return;
    navigate(`/projects/${encodeURIComponent(slug)}/search?q=${encodeURIComponent(trimmed)}`);
  };

  const navClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-2 rounded-md px-2.5 py-1.5 text-[13px] transition ${
      isActive
        ? "bg-neutral-200/80 font-medium text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
        : "text-neutral-600 hover:bg-neutral-200/50 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800/60 dark:hover:text-neutral-100"
    }`;

  return (
    <div className="flex h-screen overflow-hidden bg-white text-neutral-900 dark:bg-neutral-950 dark:text-neutral-100">
      {/* Left sidebar */}
      <aside className="flex w-64 shrink-0 flex-col border-r border-neutral-200 bg-neutral-50/70 dark:border-neutral-800/80 dark:bg-neutral-950">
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
              onClick={() => setTerminalOpen((o) => !o)}
              title="Toggle Agent Terminal (Cmd/Ctrl+J)"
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
              onClick={toggle}
              aria-label="Toggle theme"
              className="inline-flex h-7 w-7 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              {theme === "light" ? <Moon className="h-3.5 w-3.5" /> : <Sun className="h-3.5 w-3.5" />}
            </button>
          </div>
        </div>

        <div className="px-3.5 pt-3.5 pb-2">
          <div className="truncate text-sm font-semibold text-neutral-950 dark:text-neutral-50">
            {projectName}
          </div>
          <form onSubmit={handleSearchSubmit} className="relative mt-2.5">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400" />
            <input
              type="search"
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="Search vault…"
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
            <FileTree nodes={visibleTree} slug={slug} activePath={activePagePath} />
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

      {/* Main canvas */}
      <main
        className={
          isExcalidrawPage
            ? "flex flex-1 flex-col overflow-hidden"
            : "flex-1 overflow-y-auto"
        }
      >
        {isExcalidrawPage ? (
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
          onClose={() => setTerminalOpen(false)}
          onSessionCountChange={setRunningTerminals}
        />
      )}
    </div>
  );
}
