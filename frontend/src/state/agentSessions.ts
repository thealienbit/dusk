import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  type ProjectState,
  type SavedAgentSession,
  type SourceBranches,
  type TerminalPreset,
  type TerminalSessionInfo,
  type WorktreeDefaultInfo,
  type WorktreeInfo,
} from "../api";
import { useSettings } from "../settings";
import { agentProfile } from "./agentProfiles";

const PRESET_STORAGE_KEY = "dusk.terminal.preset";
/** Value of the worktree dropdown's "+ New worktree…" option. */
export const NEW_WORKTREE = "__new__";

export interface NewWorktree {
  branch: string;
  base: string;
  /** Null until edited, so it keeps following the branch name. */
  folder: string | null;
}

const EMPTY_WORKTREE: NewWorktree = { branch: "", base: "", folder: null };

/** Unsent prompts by session, kept here so leaving the agent screen does not lose them. */
let savedDrafts: Readonly<Record<string, string>> = {};

function loadStoredPreset(fallback = "agy"): string {
  try {
    return window.localStorage.getItem(PRESET_STORAGE_KEY) || fallback;
  } catch {
    return fallback;
  }
}

export function formatWorktreeOption(wt: WorktreeInfo): string {
  const branch = wt.branch || (wt.detached ? `detached @ ${wt.head || "?"}` : wt.name);
  const tag = wt.is_main ? "main" : wt.name;
  const running = wt.is_runtime_active ? " · running" : "";
  return `${branch} (${tag})${running}`;
}

export function formatRelativeTime(iso: string): string {
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "";
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diffSec < 60) return "just now";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 7) return `${diffDay}d ago`;
  return new Date(ts).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export type AgentSessions = ReturnType<typeof useAgentSessions>;

interface AgentSessionsOptions {
  slug: string;
  sources: Record<string, string>;
  onSessionCountChange?: (count: number) => void;
  /** Whether the active session is on screen. Showing one that is not running resumes it. */
  showsActive: boolean;
  /** Which previous sessions to list: those of the folder chosen for a new one, or all. */
  historyScope: "folder" | "project";
}

/** A project's agent sessions and the choices for a new one, for the agent panel and the phone. */
export function useAgentSessions({
  slug,
  sources,
  onSessionCountChange,
  showsActive,
  historyScope,
}: AgentSessionsOptions) {
  const { settings } = useSettings();
  const defaultAgentPreset = settings.defaults.agent_preset || "agy";
  const [presets, setPresets] = useState<TerminalPreset[]>([]);
  const [sessions, setSessions] = useState<TerminalSessionInfo[]>([]);
  const [sessionsLoaded, setSessionsLoaded] = useState(false);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [selectedPreset, setSelectedPreset] = useState<string>(() =>
    loadStoredPreset(defaultAgentPreset)
  );
  const [chosenRepo, setSelectedRepo] = useState<string>("");
  const [selectedWorktree, setSelectedWorktree] = useState<string>("");
  const [worktreesByRepo, setWorktreesByRepo] = useState<Record<string, WorktreeInfo[]>>({});
  const [worktreeDefaults, setWorktreeDefaults] = useState<Record<string, WorktreeDefaultInfo>>({});
  const [newWorktree, setNewWorktree] = useState<NewWorktree>(EMPTY_WORKTREE);
  const [branches, setBranches] = useState<SourceBranches | null>(null);
  const [sessionName, setSessionName] = useState("");
  const [savedSessions, setSavedSessions] = useState<SavedAgentSession[]>([]);
  const [launching, setLaunching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [drafts, setDrafts] = useState(savedDrafts);

  const repoOptions = useMemo(() => {
    const items = Object.entries(sources).map(([name, path]) => ({
      value: name,
      label: name,
      hint: path,
    }));
    items.push({ value: "vault", label: "vault", hint: "Dusk docs vault" });
    return items;
  }, [sources]);

  const refreshWorktrees = useCallback(() => {
    if (!slug) return;
    api
      .projectWorktrees(slug)
      .then((res) => {
        setWorktreesByRepo(res.repos || {});
        setWorktreeDefaults(res.defaults || {});
      })
      .catch(() => {
        // ignore
      });
  }, [slug]);

  useEffect(() => {
    refreshWorktrees();
  }, [refreshWorktrees, sources]);

  // Until the user chooses, this follows the list, which can load after the form is shown
  const selectedRepo = repoOptions.some((o) => o.value === chosenRepo)
    ? chosenRepo
    : repoOptions[0].value;

  const activeRepoWorktrees = useMemo(
    () => (selectedRepo && selectedRepo !== "vault" ? worktreesByRepo[selectedRepo] || [] : []),
    [selectedRepo, worktreesByRepo]
  );

  useEffect(() => {
    if (selectedRepo === "vault" || activeRepoWorktrees.length === 0) {
      setSelectedWorktree("");
      return;
    }
    const preferred =
      worktreeDefaults[selectedRepo]?.path ||
      activeRepoWorktrees.find((w) => w.is_default)?.path ||
      activeRepoWorktrees[0].path;
    if (selectedWorktree === NEW_WORKTREE) return;
    if (!selectedWorktree || !activeRepoWorktrees.some((w) => w.path === selectedWorktree)) {
      setSelectedWorktree(preferred);
    }
  }, [selectedRepo, activeRepoWorktrees, worktreeDefaults, selectedWorktree]);

  const creatingWorktree = selectedWorktree === NEW_WORKTREE;
  // Folders that aren't git repositories are listed without a commit.
  const canCreateWorktree = activeRepoWorktrees.some((w) => w.head);
  const canLaunch = !launching && (!creatingWorktree || newWorktree.branch.trim() !== "");

  useEffect(() => {
    setNewWorktree(EMPTY_WORKTREE);
    setBranches(null);
    if (!creatingWorktree || selectedRepo === "vault") return;
    let active = true;
    api
      .sourceBranches(slug, selectedRepo)
      .then((res) => {
        if (active) setBranches(res);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [creatingWorktree, selectedRepo, slug]);

  const resolvedLaunchCwd = useMemo(() => {
    if (selectedRepo === "vault") return "vault";
    if (selectedWorktree === NEW_WORKTREE) return undefined;
    return selectedWorktree || selectedRepo || undefined;
  }, [selectedRepo, selectedWorktree]);

  const wholeProject = historyScope === "project";
  const historyCwd = wholeProject ? undefined : resolvedLaunchCwd;
  const refreshHistory = useCallback(() => {
    if (!slug || (!wholeProject && !historyCwd)) {
      setSavedSessions([]);
      return;
    }
    api
      .terminalHistory(slug, historyCwd)
      .then((res) => setSavedSessions(res.sessions || []))
      .catch(() => setSavedSessions([]));
  }, [slug, wholeProject, historyCwd]);

  useEffect(() => {
    refreshHistory();
  }, [refreshHistory, sessions.length]);

  useEffect(() => {
    onSessionCountChange?.(sessions.filter((s) => s.alive).length);
  }, [sessions, onSessionCountChange]);

  // The project whose remembered session has been applied, so choices can be saved for it
  const tabStateSlugRef = useRef<string | null>(null);
  const [loads, setLoads] = useState(0);
  useEffect(() => {
    let active = true;
    if (tabStateSlugRef.current !== slug) {
      tabStateSlugRef.current = null;
      setSessionsLoaded(false);
    }
    Promise.all([
      api.terminalPresets(),
      api.listTerminals(slug),
      api
        .projectState(slug)
        .catch((): ProjectState => ({ mode: null, active_agent_session: null })),
    ])
      .then(([presetRes, listRes, projectState]) => {
        if (!active) return;
        setPresets(presetRes.presets);
        const preferred = loadStoredPreset(defaultAgentPreset);
        const found = presetRes.presets.find((p) => p.id === preferred && p.available);
        const fallback = presetRes.presets.find((p) => p.available);
        if (found) setSelectedPreset(found.id);
        else if (fallback) setSelectedPreset(fallback.id);

        setSessions(listRes.sessions);
        // Reopen the tab that was active, else the newest one
        const remembered = projectState.active_agent_session;
        const last = listRes.sessions[listRes.sessions.length - 1];
        const match = remembered ? listRes.sessions.find((s) => s.record_id === remembered) : undefined;
        setActiveId((match ?? last)?.id ?? null);
        tabStateSlugRef.current = slug;
        setSessionsLoaded(true);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [slug, loads]);

  /** Load everything again, such as after the connection to Dusk was lost. */
  const reload = useCallback(() => {
    setError(null);
    setLoads((n) => n + 1);
  }, []);

  // Remember the active tab for this project once its saved choice has been applied.
  // Tabs are remembered by their saved session, since tab ids change when Dusk restarts.
  const activeRecord = sessions.find((s) => s.id === activeId)?.record_id ?? null;
  useEffect(() => {
    if (tabStateSlugRef.current !== slug) return;
    api.saveProjectState(slug, { active_agent_session: activeRecord }).catch(() => {});
  }, [slug, activeRecord]);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeId) || null,
    [sessions, activeId]
  );
  const promptProfile = useMemo(
    () =>
      activeSession?.alive ? agentProfile(activeSession.preset, activeSession.label) : null,
    [activeSession?.alive, activeSession?.preset, activeSession?.label]
  );

  const updateDraft = useCallback((sessionId: string, update: (draft: string) => string) => {
    savedDrafts = { ...savedDrafts, [sessionId]: update(savedDrafts[sessionId] ?? "") };
    setDrafts(savedDrafts);
  }, []);

  /** Add a started session, or update the one it continues, and make it the active one. */
  const showStarted = useCallback((session: TerminalSessionInfo) => {
    setSessions((prev) =>
      prev.some((s) => s.id === session.id)
        ? prev.map((s) => (s.id === session.id ? session : s))
        : [...prev, session]
    );
    setActiveId(session.id);
  }, []);

  const launchTerminal = useCallback(
    async (presetId: string, cwdOverride?: string, nameOverride?: string): Promise<boolean> => {
      setLaunching(true);
      setError(null);
      try {
        window.localStorage.setItem(PRESET_STORAGE_KEY, presetId);
      } catch {
        // ignore
      }
      const chosenName = (nameOverride !== undefined ? nameOverride : sessionName).trim();
      try {
        const res = await api.createTerminal(slug, {
          preset: presetId,
          cwd: cwdOverride || resolvedLaunchCwd || undefined,
          name: chosenName || undefined,
        });
        showStarted(res.session);
        setSelectedPreset(presetId);
        setSessionName("");
        refreshHistory();
        return true;
      } catch (err) {
        setError((err as Error).message);
        return false;
      } finally {
        setLaunching(false);
      }
    },
    [slug, resolvedLaunchCwd, sessionName, refreshHistory, showStarted]
  );

  /** Launch in the selected folder, creating the new worktree first if one was asked for. */
  const launchSelected = useCallback(
    async (presetId: string): Promise<boolean> => {
      if (!canLaunch) return false;
      if (!creatingWorktree) return launchTerminal(presetId, resolvedLaunchCwd);
      setLaunching(true);
      setError(null);
      let created: WorktreeInfo;
      try {
        const res = await api.createWorktree(slug, selectedRepo, {
          branch: newWorktree.branch.trim(),
          base: newWorktree.base || branches?.default || undefined,
          folder: newWorktree.folder || undefined,
        });
        created = res.worktree;
      } catch (err) {
        setError((err as Error).message);
        setLaunching(false);
        return false;
      }
      // Select it before launching, so a failed launch can be retried in the same worktree.
      setWorktreesByRepo((prev) => ({
        ...prev,
        [selectedRepo]: [...(prev[selectedRepo] || []), created],
      }));
      setSelectedWorktree(created.path);
      return launchTerminal(presetId, created.path);
    },
    [
      canLaunch,
      creatingWorktree,
      launchTerminal,
      resolvedLaunchCwd,
      slug,
      selectedRepo,
      newWorktree,
      branches,
    ]
  );

  // A tab left open when Dusk last stopped resumes its conversation once it is shown,
  // so a restart does not start every agent at once.
  const resumingRef = useRef<string | null>(null);
  useEffect(() => {
    if (!showsActive || !activeSession?.dormant || !activeSession.record_id) return;
    if (resumingRef.current === activeSession.id) return;
    const dormantId = activeSession.id;
    resumingRef.current = dormantId;
    setError(null);
    api
      .createTerminal(slug, { resume_record_id: activeSession.record_id })
      .then((res) => {
        setSessions((prev) =>
          prev
            .filter((s) => s.id !== res.session.id)
            .map((s) => (s.id === dormantId ? res.session : s))
        );
        setActiveId((current) => (current === dormantId ? res.session.id : current));
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => {
        if (resumingRef.current === dormantId) resumingRef.current = null;
      });
  }, [slug, activeSession, showsActive]);

  const resumeSavedSession = useCallback(
    async (record: SavedAgentSession): Promise<boolean> => {
      if (record.active_terminal_id && sessions.some((s) => s.id === record.active_terminal_id)) {
        setActiveId(record.active_terminal_id);
        return true;
      }
      setLaunching(true);
      setError(null);
      try {
        const res = await api.createTerminal(slug, {
          resume_record_id: record.id,
        });
        showStarted(res.session);
        refreshHistory();
        return true;
      } catch (err) {
        setError((err as Error).message);
        return false;
      } finally {
        setLaunching(false);
      }
    },
    [slug, sessions, refreshHistory, showStarted]
  );

  const deleteSavedSession = useCallback(
    async (recordId: string) => {
      try {
        await api.deleteTerminalHistory(slug, recordId);
        setSavedSessions((prev) => prev.filter((r) => r.id !== recordId));
      } catch {
        // ignore
      }
    },
    [slug]
  );

  const renameSession = useCallback(
    async (sessionId: string, name: string) => {
      try {
        const res = await api.renameTerminal(slug, sessionId, name.trim());
        setSessions((prev) => prev.map((s) => (s.id === sessionId ? res.session : s)));
        refreshHistory();
      } catch {
        // ignore
      }
    },
    [slug, refreshHistory]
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
    async (session: TerminalSessionInfo): Promise<boolean> => {
      await closeSession(session.id);
      if (session.record_id) {
        setLaunching(true);
        setError(null);
        try {
          const res = await api.createTerminal(slug, {
            resume_record_id: session.record_id,
          });
          setSessions((prev) => [...prev, res.session]);
          setActiveId(res.session.id);
          refreshHistory();
          return true;
        } catch (err) {
          setError((err as Error).message);
        } finally {
          setLaunching(false);
        }
      }
      return launchTerminal(session.preset, session.cwd, session.name || "");
    },
    [closeSession, launchTerminal, slug, refreshHistory]
  );

  const handleExit = useCallback((sessionId: string, exitCode: number | null) => {
    setSessions((prev) =>
      prev.map((s) => (s.id === sessionId ? { ...s, alive: false, exit_code: exitCode } : s))
    );
  }, []);

  return {
    presets,
    sessions,
    sessionsLoaded,
    activeId,
    setActiveId,
    activeSession,
    /** The active agent's prompt box settings, or null if it takes every key itself. */
    promptProfile,
    drafts,
    updateDraft,
    savedSessions,
    refreshHistory,
    reload,
    error,

    // Choices for a new session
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

    /** These tell whether a session was started or shown. */
    launchSelected,
    resumeSavedSession,
    deleteSavedSession,
    renameSession,
    closeSession,
    restartSession,
    handleExit,
  };
}
