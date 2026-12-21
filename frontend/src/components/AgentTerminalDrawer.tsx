import {
  Suspense,
  lazy,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  FileText,
  FolderGit2,
  Maximize2,
  Minimize2,
  PenTool,
  Plus,
  RotateCw,
  ShieldCheck,
  Sparkles,
  Terminal as TerminalIcon,
  X,
} from "lucide-react";
import {
  api,
  type TerminalPreset,
  type TerminalSessionInfo,
} from "../api";
import type { XtermHandle } from "./XtermPane";

const XtermPane = lazy(() => import("./XtermPane"));

interface AgentTerminalDrawerProps {
  slug: string;
  projectName: string;
  sources: Record<string, string>;
  activePagePath: string | null;
  theme: "light" | "dark";
  onClose: () => void;
  onSessionCountChange?: (count: number) => void;
}

const WIDTH_STORAGE_KEY = "dusk.terminal.width";
const PRESET_STORAGE_KEY = "dusk.terminal.preset";
const DEFAULT_WIDTH = 560;
const MIN_WIDTH = 380;

function loadStoredWidth(): number {
  try {
    const raw = Number(window.localStorage.getItem(WIDTH_STORAGE_KEY));
    if (Number.isFinite(raw) && raw >= MIN_WIDTH) return raw;
  } catch {
    // ignore
  }
  return DEFAULT_WIDTH;
}

function loadStoredPreset(): string {
  try {
    return window.localStorage.getItem(PRESET_STORAGE_KEY) || "agy";
  } catch {
    return "agy";
  }
}

export function AgentTerminalDrawer({
  slug,
  projectName,
  sources,
  activePagePath,
  theme,
  onClose,
  onSessionCountChange,
}: AgentTerminalDrawerProps) {
  const [presets, setPresets] = useState<TerminalPreset[]>([]);
  const [sessions, setSessions] = useState<TerminalSessionInfo[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [selectedPreset, setSelectedPreset] = useState<string>(loadStoredPreset);
  const [selectedCwd, setSelectedCwd] = useState<string>("");
  const [launcherOpen, setLauncherOpen] = useState(false);
  const [launching, setLaunching] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [width, setWidth] = useState<number>(loadStoredWidth);
  const [maximized, setMaximized] = useState(false);
  const [dragging, setDragging] = useState(false);
  const handleRef = useRef<XtermHandle | null>(null);

  const cwdOptions = useMemo(() => {
    const items = Object.entries(sources).map(([name, path]) => ({
      value: name,
      label: name,
      hint: path,
    }));
    items.push({ value: "vault", label: "vault", hint: "Dusk docs vault" });
    return items;
  }, [sources]);

  useEffect(() => {
    if (!selectedCwd || !cwdOptions.some((o) => o.value === selectedCwd)) {
      setSelectedCwd(cwdOptions[0]?.value || "vault");
    }
  }, [cwdOptions, selectedCwd]);

  useEffect(() => {
    onSessionCountChange?.(sessions.filter((s) => s.alive).length);
  }, [sessions, onSessionCountChange]);

  useEffect(() => {
    let active = true;
    Promise.all([api.terminalPresets(), api.listTerminals(slug)])
      .then(([presetRes, listRes]) => {
        if (!active) return;
        setPresets(presetRes.presets);
        const preferred = loadStoredPreset();
        const found = presetRes.presets.find((p) => p.id === preferred && p.available);
        const fallback = presetRes.presets.find((p) => p.available);
        if (found) setSelectedPreset(found.id);
        else if (fallback) setSelectedPreset(fallback.id);

        setSessions(listRes.sessions);
        if (listRes.sessions.length > 0) {
          setActiveId(listRes.sessions[listRes.sessions.length - 1].id);
        } else {
          setActiveId(null);
        }
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [slug]);

  // Drag-to-resize on the left edge
  useEffect(() => {
    if (!dragging) return;
    const onMove = (e: MouseEvent) => {
      const maxWidth = Math.max(MIN_WIDTH + 80, window.innerWidth - 320);
      const next = Math.min(maxWidth, Math.max(MIN_WIDTH, window.innerWidth - e.clientX));
      setMaximized(false);
      setWidth(next);
    };
    const onUp = () => {
      setDragging(false);
      try {
        window.localStorage.setItem(WIDTH_STORAGE_KEY, String(Math.round(width)));
      } catch {
        // ignore
      }
    };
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
  }, [dragging, width]);

  // Persist width on drag finish
  useEffect(() => {
    if (dragging || maximized) return;
    try {
      window.localStorage.setItem(WIDTH_STORAGE_KEY, String(Math.round(width)));
    } catch {
      // ignore
    }
  }, [width, dragging, maximized]);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeId) || null,
    [sessions, activeId]
  );

  const launchTerminal = useCallback(
    async (presetId: string, cwdOverride?: string) => {
      setLaunching(true);
      setError(null);
      try {
        window.localStorage.setItem(PRESET_STORAGE_KEY, presetId);
      } catch {
        // ignore
      }
      try {
        const res = await api.createTerminal(slug, {
          preset: presetId,
          cwd: cwdOverride || selectedCwd || undefined,
        });
        setSessions((prev) => [...prev, res.session]);
        setActiveId(res.session.id);
        setSelectedPreset(presetId);
        setLauncherOpen(false);
      } catch (err) {
        setError((err as Error).message);
      } finally {
        setLaunching(false);
      }
    },
    [slug, selectedCwd]
  );

  const closeSession = useCallback(
    async (sessionId: string) => {
      try {
        await api.deleteTerminal(slug, sessionId);
      } catch {
        // ignore if already gone
      }
      setSessions((prev) => {
        const next = prev.filter((s) => s.id !== sessionId);
        if (activeId === sessionId) {
          setActiveId(next.length > 0 ? next[next.length - 1].id : null);
        }
        return next;
      });
    },
    [slug, activeId]
  );

  const restartSession = useCallback(
    async (session: TerminalSessionInfo) => {
      await closeSession(session.id);
      await launchTerminal(session.preset, session.cwd_label);
    },
    [closeSession, launchTerminal]
  );

  const handleExit = useCallback((sessionId: string, exitCode: number | null) => {
    setSessions((prev) =>
      prev.map((s) => (s.id === sessionId ? { ...s, alive: false, exit_code: exitCode } : s))
    );
  }, []);

  const insertPrompt = useCallback((text: string) => {
    if (!handleRef.current) return;
    handleRef.current.sendText(text);
  }, []);

  const quickActions = useMemo(() => {
    const actions = [
      {
        id: "bootstrap",
        label: "Bootstrap docs",
        icon: Sparkles,
        prompt: `Use Dusk MCP (select_project "${slug}") to inspect the source repository and bootstrap the initial systems/, reference/, and decisions/ docs for "${projectName}", then run audit().`,
      },
      {
        id: "drift",
        label: "Audit & close drift",
        icon: ShieldCheck,
        prompt: `Run refresh_queue() for project "${slug}" via Dusk MCP, inspect the tracked branch changes, update drifted pages and last_validated_commit, and verify audit() is clean.`,
      },
      {
        id: "diagram",
        label: "Generate diagram",
        icon: PenTool,
        prompt: `Use Dusk MCP diagram tools for project "${slug}" to build an Excalidraw architecture diagram, validate it with diagram_check(), and confirm it renders cleanly.`,
      },
    ];
    if (activePagePath && !activePagePath.endsWith(".excalidraw.md")) {
      actions.push({
        id: "page",
        label: activePagePath.split("/").slice(-1)[0],
        icon: FileText,
        prompt: `${activePagePath} `,
      });
    }
    return actions;
  }, [slug, projectName, activePagePath]);

  const drawerWidthStyle = maximized
    ? { width: "min(72vw, 1100px)" }
    : { width: `${width}px` };

  return (
    <aside
      style={drawerWidthStyle}
      className="relative flex h-screen shrink-0 flex-col border-l border-neutral-200 bg-white dark:border-neutral-800 dark:bg-[#0a0a0a]"
    >
      {/* Drag-to-resize handle on the left border */}
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize terminal panel"
        onMouseDown={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        className={`group absolute inset-y-0 -left-1 z-20 w-2 cursor-col-resize ${
          dragging ? "bg-neutral-400/40 dark:bg-neutral-500/40" : ""
        }`}
      >
        <div className="mx-auto h-full w-px bg-transparent transition group-hover:bg-neutral-400 dark:group-hover:bg-neutral-500" />
      </div>

      {/* Header: tabs + new session + window controls */}
      <div className="flex items-center gap-1.5 border-b border-neutral-200 bg-neutral-50/80 px-2.5 py-2 dark:border-neutral-800 dark:bg-neutral-950">
        <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
          {sessions.length === 0 ? (
            <div className="flex items-center gap-1.5 px-1 text-xs font-medium text-neutral-600 dark:text-neutral-300">
              <TerminalIcon className="h-3.5 w-3.5 text-neutral-400" />
              <span>Agent Terminal</span>
            </div>
          ) : (
            sessions.map((s) => {
              const isActive = s.id === activeId;
              return (
                <div
                  key={s.id}
                  onClick={() => setActiveId(s.id)}
                  className={`group flex max-w-[170px] shrink-0 cursor-pointer items-center gap-1.5 rounded-md border px-2 py-1 text-xs transition ${
                    isActive
                      ? "border-neutral-300 bg-white font-medium text-neutral-900 shadow-2xs dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-100"
                      : "border-transparent text-neutral-500 hover:bg-neutral-200/60 hover:text-neutral-800 dark:text-neutral-400 dark:hover:bg-neutral-800/70 dark:hover:text-neutral-200"
                  }`}
                >
                  <span
                    className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                      s.alive ? "bg-emerald-500" : "bg-neutral-400 dark:bg-neutral-600"
                    }`}
                  />
                  <span className="truncate">{s.label.split(" ")[0]}</span>
                  <span className="truncate font-mono text-[10px] text-neutral-400">
                    {s.cwd_label}
                  </span>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      closeSession(s.id);
                    }}
                    title="Close terminal"
                    className="ml-0.5 rounded p-0.5 text-neutral-400 opacity-70 hover:bg-neutral-200 hover:text-neutral-900 hover:opacity-100 dark:hover:bg-neutral-700 dark:hover:text-neutral-100"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </div>
              );
            })
          )}
        </div>

        <button
          type="button"
          onClick={() => setLauncherOpen((o) => !o)}
          title="Launch new agent or shell tab"
          className={`inline-flex h-7 items-center gap-1 rounded-md border px-2 text-xs font-medium transition ${
            launcherOpen
              ? "border-neutral-900 bg-neutral-900 text-white dark:border-neutral-100 dark:bg-neutral-100 dark:text-neutral-950"
              : "border-neutral-200 bg-white text-neutral-700 hover:border-neutral-300 hover:text-neutral-950 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:border-neutral-700 dark:hover:text-neutral-100"
          }`}
        >
          <Plus className="h-3.5 w-3.5" />
          <span>New</span>
        </button>

        <button
          type="button"
          onClick={() => setMaximized((m) => !m)}
          title={maximized ? "Restore width" : "Expand panel"}
          className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
        >
          {maximized ? (
            <Minimize2 className="h-3.5 w-3.5" />
          ) : (
            <Maximize2 className="h-3.5 w-3.5" />
          )}
        </button>

        <button
          type="button"
          onClick={onClose}
          title="Hide panel (sessions stay running)"
          className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      {/* Inline launcher popover when "+ New" is clicked */}
      {launcherOpen && (
        <div className="border-b border-neutral-200 bg-neutral-50 px-3 py-2.5 dark:border-neutral-800 dark:bg-neutral-900/80">
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedPreset}
              onChange={(e) => setSelectedPreset(e.target.value)}
              aria-label="Select agent CLI"
              className="rounded-md border border-neutral-200 bg-white px-2 py-1 text-xs text-neutral-800 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-200"
            >
              {presets.map((p) => (
                <option key={p.id} value={p.id} disabled={!p.available}>
                  {p.label}
                  {!p.available ? " (not installed)" : ""}
                </option>
              ))}
            </select>

            <div className="flex items-center gap-1">
              <FolderGit2 className="h-3.5 w-3.5 text-neutral-400" />
              <select
                value={selectedCwd}
                onChange={(e) => setSelectedCwd(e.target.value)}
                aria-label="Working directory"
                className="max-w-[150px] rounded-md border border-neutral-200 bg-white px-2 py-1 font-mono text-xs text-neutral-700 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-300"
              >
                {cwdOptions.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <button
              type="button"
              disabled={launching}
              onClick={() => launchTerminal(selectedPreset, selectedCwd)}
              className="ml-auto inline-flex items-center gap-1 rounded-md bg-neutral-900 px-2.5 py-1 text-xs font-medium text-white transition hover:bg-neutral-800 disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-950 dark:hover:bg-neutral-200"
            >
              {launching ? "Starting…" : "Launch"}
            </button>
          </div>
        </div>
      )}

      {/* Slim quick-action bar when a live session is active */}
      {activeSession && (
        <div className="flex items-center gap-1.5 overflow-x-auto border-b border-neutral-200/80 bg-neutral-50/50 px-2.5 py-1.5 dark:border-neutral-800/80 dark:bg-neutral-950">
          {quickActions.map((action) => {
            const Icon = action.icon;
            return (
              <button
                key={action.id}
                type="button"
                disabled={!activeSession.alive}
                onClick={() => insertPrompt(action.prompt)}
                title="Insert into terminal input (press Enter to run)"
                className="inline-flex shrink-0 items-center gap-1 rounded-md border border-neutral-200 bg-white px-2 py-0.5 text-[11px] font-medium text-neutral-700 transition hover:border-neutral-300 hover:bg-neutral-100 disabled:opacity-40 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:border-neutral-700 dark:hover:bg-neutral-800"
              >
                <Icon className="h-3 w-3 text-neutral-400" />
                <span className="max-w-[140px] truncate">{action.label}</span>
              </button>
            );
          })}
          {!activeSession.alive && (
            <button
              type="button"
              onClick={() => restartSession(activeSession)}
              className="ml-auto inline-flex shrink-0 items-center gap-1 rounded-md border border-neutral-300 bg-white px-2 py-0.5 text-[11px] font-medium text-neutral-800 hover:bg-neutral-100 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
            >
              <RotateCw className="h-3 w-3" />
              Restart
            </button>
          )}
        </div>
      )}

      {error && (
        <div className="border-b border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
          {error}
        </div>
      )}

      {/* Main terminal viewport or launch screen */}
      <div className="relative min-h-0 flex-1">
        {activeSession ? (
          <Suspense
            fallback={
              <div className="flex h-full items-center justify-center text-xs text-neutral-400">
                Loading terminal…
              </div>
            }
          >
            <XtermPane
              key={activeSession.id}
              slug={slug}
              sessionId={activeSession.id}
              theme={theme}
              onExit={(code) => handleExit(activeSession.id, code)}
              onReady={(h) => {
                handleRef.current = h;
              }}
            />
          </Suspense>
        ) : (
          <div className="flex h-full flex-col justify-center px-6 py-8">
            <div className="mx-auto w-full max-w-sm space-y-5">
              <div>
                <div className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-neutral-200 bg-neutral-50 text-neutral-700 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-200">
                  <TerminalIcon className="h-4 w-4" />
                </div>
                <h2 className="mt-3 text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                  Launch an interactive agent in {projectName}
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
                  Runs your local CLI directly in a live PTY. Sessions keep running while you browse docs, and edited pages reload automatically.
                </p>
              </div>

              <div className="space-y-1.5">
                <label className="block text-[11px] font-medium tracking-wider text-neutral-400 uppercase">
                  Working Directory
                </label>
                <select
                  value={selectedCwd}
                  onChange={(e) => setSelectedCwd(e.target.value)}
                  className="w-full rounded-md border border-neutral-200 bg-white px-2.5 py-1.5 font-mono text-xs text-neutral-800 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-200"
                >
                  {cwdOptions.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label} — {opt.hint}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <div className="text-[11px] font-medium tracking-wider text-neutral-400 uppercase">
                  Choose CLI
                </div>
                <div className="grid grid-cols-1 gap-1.5">
                  {presets.map((preset) => (
                    <button
                      key={preset.id}
                      type="button"
                      disabled={!preset.available || launching}
                      onClick={() => launchTerminal(preset.id, selectedCwd)}
                      className="flex items-center justify-between rounded-lg border border-neutral-200 bg-white px-3 py-2 text-left transition hover:border-neutral-400 hover:bg-neutral-50 disabled:cursor-not-allowed disabled:opacity-45 dark:border-neutral-800 dark:bg-neutral-900/70 dark:hover:border-neutral-600 dark:hover:bg-neutral-900"
                    >
                      <div className="min-w-0">
                        <div className="text-xs font-medium text-neutral-900 dark:text-neutral-100">
                          {preset.label}
                        </div>
                        <div className="truncate text-[11px] text-neutral-500 dark:text-neutral-400">
                          {preset.available ? preset.description : "Not found on PATH"}
                        </div>
                      </div>
                      <span className="ml-3 shrink-0 font-mono text-[11px] text-neutral-400">
                        {preset.available ? "Launch →" : "—"}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
