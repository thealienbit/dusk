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
  GitBranch,
  History,
  Maximize2,
  Minimize2,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  RotateCw,
  Terminal as TerminalIcon,
  Trash2,
  X,
} from "lucide-react";
import { api, type SavedAgentSession } from "../api";
import { subscribeDuskCommands } from "../keybindings";
import {
  NEW_WORKTREE,
  formatRelativeTime,
  formatWorktreeOption,
  useAgentSessions,
} from "../state/agentSessions";
import { appendToDraft } from "../state/promptRules";
import { AgentIcon } from "./AgentIcon";
import { agentQuickActions } from "./agentQuickActions";
import { NewWorktreeFields } from "./NewWorktreeFields";
import { PromptBox, type PromptBoxHandle, type TerminalConnection } from "./PromptBox";
import type { XtermHandle } from "./XtermPane";

const XtermPane = lazy(() => import("./XtermPane"));

/** A prompt to fill in for an agent, and what to tell the user once that is done. */
export interface AgentRequest {
  text: string;
  toast: string;
}

interface AgentTerminalDrawerProps {
  slug: string;
  projectName: string;
  sources: Record<string, string>;
  activePagePath: string | null;
  isActivePane?: boolean;
  onFocusPane?: () => void;
  onClose: () => void;
  onSessionCountChange?: (count: number) => void;
  onToast?: (message: string) => void;
  /** Waits until an agent can take it. Without one, the panel asks the user to start one. */
  request?: AgentRequest | null;
  /** The request was filled in, or the user decided against it. */
  onRequestDone?: () => void;
}

const WIDTH_STORAGE_KEY = "dusk.terminal.width";
const DEFAULT_WIDTH = 560;
const MIN_WIDTH = 380;

function clampWidth(width: number): number {
  const max = Math.max(MIN_WIDTH + 80, window.innerWidth - 320);
  return Math.min(max, Math.max(MIN_WIDTH, width));
}

function loadStoredWidth(): number {
  try {
    const raw = Number(window.localStorage.getItem(WIDTH_STORAGE_KEY));
    if (Number.isFinite(raw) && raw >= MIN_WIDTH) return raw;
  } catch {
    // ignore
  }
  return DEFAULT_WIDTH;
}

interface AgentPanelState {
  open: boolean;
  width: number;
}

// The panel's open state and width are kept on the server for all projects, and cached
// here so moving between Dusk pages restores them without waiting for the server.
let panelState: AgentPanelState | null = null;
let panelLoad: Promise<AgentPanelState> | null = null;
let panelSaveTimer: number | undefined;
let panelSavePending = false;

/** The agent panel's state if it has been loaded, else null. */
export function cachedAgentPanelState(): AgentPanelState | null {
  return panelState;
}

/** Load the agent panel's state from the server, falling back to this browser's old width. */
export function loadAgentPanelState(): Promise<AgentPanelState> {
  if (panelState) return Promise.resolve(panelState);
  panelLoad ??= api
    .uiState()
    .then(
      (res) => res.agent_panel,
      () => undefined
    )
    .then((saved) => {
      const width =
        typeof saved?.width === "number" && saved.width >= MIN_WIDTH
          ? saved.width
          : loadStoredWidth();
      panelState ??= { open: Boolean(saved?.open), width };
      return panelState;
    });
  return panelLoad;
}

function flushAgentPanelState(keepalive = false) {
  window.clearTimeout(panelSaveTimer);
  if (!panelSavePending || !panelState) return;
  panelSavePending = false;
  api.saveUiState("agent_panel", panelState, keepalive).catch(() => {
    // the next change saves again
  });
}

/** Remember the agent panel's open state or width; saved shortly after the last change. */
export function saveAgentPanelState(patch: Partial<AgentPanelState>) {
  const current = panelState ?? { open: false, width: loadStoredWidth() };
  const next = { ...current, ...patch, width: Math.round(patch.width ?? current.width) };
  if (panelState && next.open === panelState.open && next.width === panelState.width) return;
  panelState = next;
  panelSavePending = true;
  window.clearTimeout(panelSaveTimer);
  panelSaveTimer = window.setTimeout(() => flushAgentPanelState(), 400);
}

window.addEventListener("pagehide", () => flushAgentPanelState(true));
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") flushAgentPanelState(true);
});

export function AgentTerminalDrawer({
  slug,
  projectName,
  sources,
  activePagePath,
  isActivePane = false,
  onFocusPane,
  onClose,
  onSessionCountChange,
  onToast,
  request = null,
  onRequestDone,
}: AgentTerminalDrawerProps) {
  const {
    presets,
    sessions,
    sessionsLoaded,
    activeId,
    setActiveId,
    activeSession,
    promptProfile,
    drafts,
    updateDraft,
    savedSessions,
    refreshHistory,
    error,
    selectedPreset,
    setSelectedPreset,
    repoOptions,
    selectedRepo,
    setSelectedRepo,
    activeRepoWorktrees,
    refreshWorktrees,
    selectedWorktree,
    setSelectedWorktree,
    canCreateWorktree,
    creatingWorktree,
    newWorktree,
    setNewWorktree,
    branches,
    sessionName,
    setSessionName,
    canLaunch,
    launching,
    launchSelected,
    resumeSavedSession,
    deleteSavedSession,
    renameSession,
    closeSession,
    restartSession,
    handleExit,
  } = useAgentSessions({
    slug,
    sources,
    onSessionCountChange,
    showsActive: true,
    historyScope: "folder",
  });
  const [editingTabId, setEditingTabId] = useState<string | null>(null);
  const [editingTabName, setEditingTabName] = useState("");
  const [launcherOpen, setLauncherOpen] = useState(false);
  const [width, setWidth] = useState<number>(
    () => cachedAgentPanelState()?.width ?? loadStoredWidth()
  );
  const [maximized, setMaximized] = useState(false);
  const [dragging, setDragging] = useState(false);
  const handleRef = useRef<XtermHandle | null>(null);
  const promptRef = useRef<PromptBoxHandle | null>(null);
  // Sessions last used through the agent's own input instead of the prompt box
  const [agentInputIds, setAgentInputIds] = useState<ReadonlySet<string>>(new Set());
  const [connection, setConnection] = useState<TerminalConnection>("connecting");
  const [reconnects, setReconnects] = useState(0);
  const drawerRef = useRef<HTMLElement | null>(null);
  const activeTabRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!launcherOpen) return;
    refreshWorktrees();
    refreshHistory();
  }, [launcherOpen, refreshWorktrees, refreshHistory]);

  const launch = async (presetId: string) => {
    if (await launchSelected(presetId)) setLauncherOpen(false);
  };

  const resume = async (record: SavedAgentSession) => {
    if (await resumeSavedSession(record)) setLauncherOpen(false);
  };

  const commitTabRename = (sessionId: string) => {
    setEditingTabId(null);
    void renameSession(sessionId, editingTabName);
  };

  // Drag-to-resize on the left edge
  useEffect(() => {
    if (!dragging) return;
    const onMove = (e: MouseEvent) => {
      setMaximized(false);
      setWidth(clampWidth(window.innerWidth - e.clientX));
    };
    const onUp = () => setDragging(false);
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
  }, [dragging]);

  // Remember the width once a drag ends (the zoomed width is not kept)
  useEffect(() => {
    if (dragging || maximized) return;
    saveAgentPanelState({ width });
  }, [width, dragging, maximized]);

  useEffect(() => {
    activeTabRef.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [activeId, sessions.length]);

  const usesAgentInput = Boolean(activeId && agentInputIds.has(activeId));

  useEffect(() => setConnection("connecting"), [activeId, reconnects]);

  const setUsesAgentInput = useCallback((sessionId: string, value: boolean) => {
    setAgentInputIds((prev) => {
      if (prev.has(sessionId) === value) return prev;
      const next = new Set(prev);
      if (value) next.add(sessionId);
      else next.delete(sessionId);
      return next;
    });
  }, []);

  /** Put text where the user writes to the agent: the prompt box if there is one. */
  const insertPrompt = useCallback(
    (text: string): boolean => {
      if (promptProfile && activeId) {
        updateDraft(activeId, (draft) => appendToDraft(draft, text));
        promptRef.current?.focus();
        return true;
      }
      if (!handleRef.current) return false;
      handleRef.current.sendText(text);
      return true;
    },
    [promptProfile, activeId, updateDraft]
  );

  // Fill in a requested prompt once an agent can take it, asking for an agent first if needed
  const [askingForAgent, setAskingForAgent] = useState(false);
  useEffect(() => {
    if (!request) {
      setAskingForAgent(false);
      return;
    }
    if (!sessionsLoaded) return;
    if (promptProfile && activeId) {
      updateDraft(activeId, (draft) => appendToDraft(draft, request.text));
      onFocusPane?.();
      window.setTimeout(() => promptRef.current?.focus(), 20);
      if (askingForAgent) setLauncherOpen(false);
      onToast?.(request.toast);
      onRequestDone?.();
    } else if (activeSession?.dormant && activeSession.preset !== "shell") {
      return; // it is being resumed
    } else if (!askingForAgent) {
      setAskingForAgent(true);
      if (activeSession) setLauncherOpen(true); // without a tab, the panel shows its start screen
    } else if (activeSession && !launcherOpen) {
      onRequestDone?.(); // the user closed the launcher, or started a shell
    }
  }, [
    request,
    sessionsLoaded,
    promptProfile,
    activeId,
    activeSession,
    askingForAgent,
    launcherOpen,
    updateDraft,
    onFocusPane,
    onToast,
    onRequestDone,
  ]);

  // Subscribe to tmux/Neovim-style terminal keybinding commands
  useEffect(() => {
    return subscribeDuskCommands((cmd) => {
      if (cmd.type === "terminal:new") {
        setLauncherOpen((o) => !o);
        return;
      }
      if (cmd.type === "terminal:zoom") {
        setMaximized((m) => !m);
        return;
      }
      if (cmd.type === "terminal:resize") {
        // While zoomed, continue from the width on screen instead of the saved one.
        const zoomedWidth = maximized ? drawerRef.current?.offsetWidth : undefined;
        setMaximized(false);
        setWidth((w) => clampWidth((zoomedWidth ?? w) + cmd.delta));
        return;
      }
      if (cmd.type === "terminal:focus") {
        onFocusPane?.();
        window.setTimeout(() => {
          if (promptProfile && !usesAgentInput) promptRef.current?.focus();
          else handleRef.current?.focus();
        }, 20);
        return;
      }
      if (cmd.type === "terminal:toggle-input") {
        if (!promptProfile) return;
        onFocusPane?.();
        if (promptRef.current?.hasFocus()) handleRef.current?.focus();
        else promptRef.current?.focus();
        return;
      }
      if (cmd.type === "terminal:cycle") {
        if (sessions.length <= 1) return;
        const idx = sessions.findIndex((s) => s.id === activeId);
        const nextIdx = (Math.max(0, idx) + cmd.delta + sessions.length) % sessions.length;
        setActiveId(sessions[nextIdx].id);
        return;
      }
      if (cmd.type === "terminal:index") {
        const target = sessions[cmd.index];
        if (target) setActiveId(target.id);
        return;
      }
      if (cmd.type === "terminal:close-active") {
        if (activeId) void closeSession(activeId);
        return;
      }
      if (cmd.type === "terminal:send") {
        if (insertPrompt(cmd.text)) {
          onFocusPane?.();
          if (cmd.toast) onToast?.(cmd.toast);
        } else {
          onToast?.("Launch a terminal tab first");
        }
      }
    });
  }, [
    sessions,
    activeId,
    maximized,
    promptProfile,
    usesAgentInput,
    insertPrompt,
    closeSession,
    onFocusPane,
    onToast,
  ]);

  const quickActions = useMemo(() => {
    const actions = agentQuickActions(slug, projectName);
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
      ref={drawerRef}
      style={drawerWidthStyle}
      onMouseDownCapture={() => onFocusPane?.()}
      className={`relative flex h-full shrink-0 flex-col bg-white dark:bg-neutral-950 ${
        isActivePane
          ? "border-l-2 border-l-[#ff9e64]"
          : "border-l border-neutral-200 dark:border-neutral-800"
      }`}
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
            sessions.map((s, index) => {
              const isActive = s.id === activeId;
              const isEditing = editingTabId === s.id;
              const name = s.name?.trim();
              return (
                <div
                  key={s.id}
                  ref={isActive ? activeTabRef : undefined}
                  onClick={() => setActiveId(s.id)}
                  onDoubleClick={() => {
                    setEditingTabId(s.id);
                    setEditingTabName(s.name || "");
                  }}
                  title={`${s.dormant ? "Not running; opens when selected\n" : ""}${
                    name ? `${name} (${s.label})` : s.label
                  } — ${s.cwd}${
                    s.cli_session_id ? `\nSession ID: ${s.cli_session_id}` : ""
                  }\nDouble-click to rename`}
                  className={`group flex max-w-[200px] shrink-0 cursor-pointer items-center gap-1.5 rounded-md border px-2 py-1 text-xs transition ${
                    s.dormant ? "opacity-60" : ""
                  } ${
                    isActive
                      ? "border-neutral-300 bg-white font-medium text-neutral-900 shadow-2xs dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-100"
                      : "border-transparent text-neutral-500 hover:bg-neutral-200/60 hover:text-neutral-800 dark:text-neutral-400 dark:hover:bg-neutral-800/70 dark:hover:text-neutral-200"
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex h-4 items-center gap-1.5">
                      <span className="shrink-0 font-mono text-[10px] text-neutral-400">
                        {index + 1}
                      </span>
                      <span className="relative shrink-0">
                        <AgentIcon preset={s.preset} label={s.label} />
                        <span
                          className={`absolute -right-1 -bottom-0.5 h-1.5 w-1.5 rounded-full ring-1 ring-white dark:ring-neutral-900 ${
                            s.alive ? "bg-emerald-500" : "bg-neutral-400 dark:bg-neutral-600"
                          }`}
                        />
                      </span>
                      {isEditing ? (
                        <input
                          autoFocus
                          type="text"
                          value={editingTabName}
                          onChange={(e) => setEditingTabName(e.target.value)}
                          onClick={(e) => e.stopPropagation()}
                          onBlur={() => commitTabRename(s.id)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") {
                              e.preventDefault();
                              commitTabRename(s.id);
                            } else if (e.key === "Escape") {
                              e.preventDefault();
                              setEditingTabId(null);
                            }
                          }}
                          placeholder={s.label.split(" ")[0]}
                          className="h-4 w-28 rounded border border-neutral-300 bg-white px-1 py-0 text-xs text-neutral-900 focus:outline-none dark:border-neutral-600 dark:bg-neutral-950 dark:text-neutral-100"
                        />
                      ) : (
                        <>
                          {name && <span className="truncate">{name}</span>}
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setEditingTabId(s.id);
                              setEditingTabName(s.name || "");
                            }}
                            title="Rename session"
                            className="ml-auto rounded p-0.5 text-neutral-400 opacity-0 transition group-hover:opacity-70 hover:bg-neutral-200 hover:text-neutral-900 hover:!opacity-100 dark:hover:bg-neutral-700 dark:hover:text-neutral-100"
                          >
                            <Pencil className="h-2.5 w-2.5" />
                          </button>
                        </>
                      )}
                    </div>
                    <div className="truncate font-mono text-[10px] leading-3.5 font-normal text-neutral-400 dark:text-neutral-500">
                      {s.cwd_label}
                    </div>
                  </div>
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
              ? "border-neutral-900 bg-neutral-900 text-white dark:border-neutral-100 dark:bg-solid dark:text-neutral-950"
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

      {request && askingForAgent && (
        <p
          role="status"
          className="border-b border-neutral-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-neutral-800 dark:bg-amber-950/30 dark:text-amber-200"
        >
          Start an agent to design with. The prompt is filled in once it runs.
        </p>
      )}

      {/* Inline launcher popover when "+ New" is clicked */}
      {launcherOpen && (
        <div className="space-y-2.5 border-b border-neutral-200 bg-neutral-50 px-3 py-2.5 dark:border-neutral-800 dark:bg-neutral-900/80">
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={sessionName}
              onChange={(e) => setSessionName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  void launch(selectedPreset);
                } else if (e.key === "Escape") {
                  e.preventDefault();
                  setLauncherOpen(false);
                }
              }}
              placeholder="Session name (optional, e.g. Fix auth bug)"
              className="min-w-0 flex-1 rounded-md border border-neutral-200 bg-white px-2.5 py-1 text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:placeholder:text-neutral-500"
            />
            <button
              type="button"
              disabled={!canLaunch}
              onClick={() => void launch(selectedPreset)}
              className="inline-flex shrink-0 items-center gap-1 rounded-md bg-neutral-900 px-2.5 py-1 text-xs font-medium text-white transition hover:bg-neutral-800 disabled:opacity-50 dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover"
            >
              {launching ? "Starting…" : creatingWorktree ? "Create & launch" : "Launch"}
            </button>
          </div>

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
                value={selectedRepo}
                onChange={(e) => setSelectedRepo(e.target.value)}
                aria-label="Source repository"
                className="max-w-[140px] rounded-md border border-neutral-200 bg-white px-2 py-1 font-mono text-xs text-neutral-700 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-300"
              >
                {repoOptions.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            {activeRepoWorktrees.length > 0 && (
              <div className="flex min-w-0 items-center gap-1">
                <GitBranch className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                <select
                  value={selectedWorktree}
                  onChange={(e) => setSelectedWorktree(e.target.value)}
                  aria-label="Git worktree"
                  className="max-w-[200px] rounded-md border border-neutral-200 bg-white px-2 py-1 font-mono text-xs text-neutral-700 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-300"
                >
                  {activeRepoWorktrees.map((wt) => (
                    <option key={wt.path} value={wt.path}>
                      {formatWorktreeOption(wt)}
                    </option>
                  ))}
                  {canCreateWorktree && <option value={NEW_WORKTREE}>+ New worktree…</option>}
                </select>
              </div>
            )}

            <button
              type="button"
              onClick={() => {
                refreshWorktrees();
                refreshHistory();
              }}
              title="Refresh worktrees & saved sessions"
              className="inline-flex h-6 w-6 items-center justify-center rounded-md text-neutral-400 transition hover:bg-neutral-200/70 hover:text-neutral-800 dark:hover:bg-neutral-800 dark:hover:text-neutral-200"
            >
              <RefreshCw className="h-3 w-3" />
            </button>
          </div>

          {creatingWorktree && (
            <NewWorktreeFields
              value={newWorktree}
              repoPath={sources[selectedRepo] || ""}
              branches={branches}
              onChange={setNewWorktree}
              onSubmit={() => void launch(selectedPreset)}
              onCancel={() => setLauncherOpen(false)}
            />
          )}

          {savedSessions.length > 0 && (
            <div className="border-t border-neutral-200/80 pt-2 dark:border-neutral-800/80">
              <div className="mb-1.5 flex items-center justify-between text-[10.5px] font-medium tracking-wider text-neutral-400 uppercase">
                <span className="inline-flex items-center gap-1">
                  <History className="h-3 w-3" />
                  Previous sessions in this worktree
                </span>
                <span className="font-mono">{savedSessions.length}</span>
              </div>
              <div className="max-h-36 space-y-1 overflow-y-auto pr-0.5">
                {savedSessions.map((rec) => {
                  const isRunning = Boolean(rec.active_terminal_id);
                  return (
                    <div
                      key={rec.id}
                      className="group flex items-center gap-2 rounded-md border border-neutral-200/80 bg-white px-2 py-1.5 text-xs transition hover:border-neutral-300 dark:border-neutral-800 dark:bg-neutral-950 dark:hover:border-neutral-700"
                    >
                      <button
                        type="button"
                        disabled={launching}
                        onClick={() => void resume(rec)}
                        className="flex min-w-0 flex-1 items-center gap-2 text-left"
                        title={
                          rec.cli_session_id
                            ? `Resume ${rec.preset_label} session ${rec.cli_session_id}`
                            : `Continue ${rec.preset_label} session in ${rec.cwd}`
                        }
                      >
                        <Play className="h-3 w-3 shrink-0 text-neutral-400 group-hover:text-neutral-900 dark:group-hover:text-neutral-100" />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <span className="truncate font-medium text-neutral-900 dark:text-neutral-100">
                              {rec.name || rec.preset_label}
                            </span>
                            <span className="shrink-0 rounded bg-neutral-100 px-1 py-0.2 font-mono text-[9.5px] text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400">
                              {rec.preset}
                            </span>
                            {isRunning && (
                              <span className="shrink-0 rounded bg-emerald-500/15 px-1 py-0.2 font-mono text-[9.5px] text-emerald-700 dark:text-emerald-300">
                                open
                              </span>
                            )}
                          </div>
                          <div className="flex items-center gap-2 font-mono text-[10px] text-neutral-400">
                            {rec.cli_session_id && (
                              <span>{rec.cli_session_id.slice(0, 8)}</span>
                            )}
                            <span>{formatRelativeTime(rec.last_used_at)}</span>
                          </div>
                        </div>
                      </button>
                      <button
                        type="button"
                        onClick={() => void deleteSavedSession(rec.id)}
                        title="Remove from saved history"
                        className="rounded p-1 text-neutral-400 opacity-0 transition group-hover:opacity-70 hover:bg-neutral-100 hover:text-rose-600 hover:!opacity-100 dark:hover:bg-neutral-800 dark:hover:text-rose-400"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Slim quick-action bar when a live session is active */}
      {activeSession && !activeSession.dormant && (
        <div className="flex items-center gap-1.5 overflow-x-auto border-b border-neutral-200/80 bg-neutral-50/50 px-2.5 py-1.5 dark:border-neutral-800/80 dark:bg-neutral-950">
          {!promptProfile && (
            <button
              type="button"
              disabled={!activeSession.alive}
              onClick={() => insertPrompt("\x1b")}
              title="Send Esc (\x1b) to terminal (tip: Ctrl+[ also sends Esc)"
              className="inline-flex shrink-0 items-center rounded-md border border-neutral-200 bg-white px-2 py-0.5 font-mono text-[11px] font-medium text-neutral-700 transition hover:border-neutral-300 hover:bg-neutral-100 disabled:opacity-40 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:border-neutral-700 dark:hover:bg-neutral-800"
            >
              Esc
            </button>
          )}
          {quickActions.map((action) => {
            const Icon = action.icon;
            return (
              <button
                key={action.id}
                type="button"
                disabled={!activeSession.alive}
                onClick={() => insertPrompt(action.prompt)}
                title="Insert into the prompt (press Enter to run)"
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
      <div
        className="relative min-h-0 flex-1"
        onFocusCapture={() => activeId && setUsesAgentInput(activeId, true)}
      >
        {activeSession?.dormant ? (
          <div className="flex h-full items-center justify-center text-xs text-neutral-400">
            Resuming {activeSession.name?.trim() || activeSession.label}…
          </div>
        ) : activeSession ? (
          <Suspense
            fallback={
              <div className="flex h-full items-center justify-center text-xs text-neutral-400">
                Loading terminal…
              </div>
            }
          >
            <XtermPane
              key={`${activeSession.id}:${reconnects}`}
              slug={slug}
              sessionId={activeSession.id}
              autoFocus={!promptProfile || usesAgentInput}
              onConnectionChange={(open) => setConnection(open ? "open" : "lost")}
              onExit={(code) => handleExit(activeSession.id, code)}
              onReady={(h) => {
                handleRef.current = h;
              }}
            />
          </Suspense>
        ) : (
          <div className="flex h-full flex-col overflow-y-auto px-6 py-8">
            <div className="mx-auto my-auto w-full max-w-sm space-y-5">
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

              <div className="space-y-2.5">
                <div className="space-y-1">
                  <div className="flex items-center justify-between">
                    <label className="block text-[11px] font-medium tracking-wider text-neutral-400 uppercase">
                      Repository
                    </label>
                    <button
                      type="button"
                      onClick={refreshWorktrees}
                      title="Refresh discovered worktrees"
                      className="inline-flex items-center gap-1 text-[11px] text-neutral-400 hover:text-neutral-700 dark:hover:text-neutral-200"
                    >
                      <RefreshCw className="h-3 w-3" />
                      <span>Refresh</span>
                    </button>
                  </div>
                  <select
                    value={selectedRepo}
                    onChange={(e) => setSelectedRepo(e.target.value)}
                    className="w-full rounded-md border border-neutral-200 bg-white px-2.5 py-1.5 font-mono text-xs text-neutral-800 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-200"
                  >
                    {repoOptions.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label} — {opt.hint}
                      </option>
                    ))}
                  </select>
                </div>

                {activeRepoWorktrees.length > 0 && (
                  <div className="space-y-1">
                    <label className="flex items-center justify-between text-[11px] font-medium tracking-wider text-neutral-400 uppercase">
                      <span>Worktree / Branch</span>
                      <span className="font-mono text-[10px] normal-case text-neutral-400">
                        {activeRepoWorktrees.length} available
                      </span>
                    </label>
                    <select
                      value={selectedWorktree}
                      onChange={(e) => setSelectedWorktree(e.target.value)}
                      className="w-full rounded-md border border-neutral-200 bg-white px-2.5 py-1.5 font-mono text-xs text-neutral-800 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-200"
                    >
                      {activeRepoWorktrees.map((wt) => (
                        <option key={wt.path} value={wt.path}>
                          {formatWorktreeOption(wt)} — {wt.path}
                        </option>
                      ))}
                      {canCreateWorktree && <option value={NEW_WORKTREE}>+ New worktree…</option>}
                    </select>
                    {creatingWorktree && !launcherOpen && (
                      <NewWorktreeFields
                        value={newWorktree}
                        repoPath={sources[selectedRepo] || ""}
                        branches={branches}
                        onChange={setNewWorktree}
                      />
                    )}
                  </div>
                )}

                <div className="space-y-1">
                  <label className="block text-[11px] font-medium tracking-wider text-neutral-400 uppercase">
                    Session Name (optional)
                  </label>
                  <input
                    type="text"
                    value={sessionName}
                    onChange={(e) => setSessionName(e.target.value)}
                    placeholder="e.g. Fix webhook retry, Docs audit…"
                    className="w-full rounded-md border border-neutral-200 bg-white px-2.5 py-1.5 text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-100 dark:placeholder:text-neutral-500"
                  />
                </div>
              </div>

              {savedSessions.length > 0 && (
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-[11px] font-medium tracking-wider text-neutral-400 uppercase">
                    <span className="inline-flex items-center gap-1">
                      <History className="h-3 w-3" />
                      Resume Previous Session
                    </span>
                    <span className="font-mono text-[10px]">{savedSessions.length}</span>
                  </div>
                  <div className="max-h-40 space-y-1 overflow-y-auto pr-0.5">
                    {savedSessions.map((rec) => (
                      <div
                        key={rec.id}
                        className="group flex items-center gap-2 rounded-lg border border-neutral-200 bg-white px-2.5 py-2 transition hover:border-neutral-400 dark:border-neutral-800 dark:bg-neutral-900/70 dark:hover:border-neutral-600"
                      >
                        <button
                          type="button"
                          disabled={launching}
                          onClick={() => void resume(rec)}
                          className="flex min-w-0 flex-1 items-center gap-2 text-left"
                        >
                          <Play className="h-3.5 w-3.5 shrink-0 text-neutral-400 group-hover:text-neutral-900 dark:group-hover:text-neutral-100" />
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-1.5">
                              <span className="truncate text-xs font-medium text-neutral-900 dark:text-neutral-100">
                                {rec.name || rec.preset_label}
                              </span>
                              <span className="shrink-0 rounded bg-neutral-100 px-1.5 py-0.2 font-mono text-[10px] text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400">
                                {rec.preset}
                              </span>
                            </div>
                            <div className="mt-0.5 flex items-center gap-2 font-mono text-[10px] text-neutral-400">
                              {rec.cli_session_id && <span>{rec.cli_session_id.slice(0, 8)}</span>}
                              <span>{formatRelativeTime(rec.last_used_at)}</span>
                            </div>
                          </div>
                        </button>
                        <button
                          type="button"
                          onClick={() => void deleteSavedSession(rec.id)}
                          title="Remove from saved history"
                          className="rounded p-1 text-neutral-400 opacity-0 transition group-hover:opacity-70 hover:bg-neutral-100 hover:text-rose-600 hover:!opacity-100 dark:hover:bg-neutral-800 dark:hover:text-rose-400"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="space-y-1.5">
                <div className="text-[11px] font-medium tracking-wider text-neutral-400 uppercase">
                  Choose CLI
                </div>
                <div className="grid grid-cols-1 gap-1.5">
                  {presets.map((preset) => (
                    <button
                      key={preset.id}
                      type="button"
                      disabled={!preset.available || !canLaunch}
                      onClick={() => void launch(preset.id)}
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
                        {!preset.available ? "—" : creatingWorktree ? "Create & launch →" : "Launch →"}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>

      {activeSession && promptProfile && (
        <PromptBox
          key={activeSession.id}
          ref={promptRef}
          slug={slug}
          sessionId={activeSession.id}
          profile={promptProfile}
          draft={drafts[activeSession.id] ?? ""}
          onDraftChange={(update) => updateDraft(activeSession.id, update)}
          terminal={() => handleRef.current}
          connection={connection}
          onReconnect={() => setReconnects((n) => n + 1)}
          agentFocused={usesAgentInput}
          autoFocus={!usesAgentInput}
          onFocus={() => setUsesAgentInput(activeSession.id, false)}
        />
      )}
    </aside>
  );
}
