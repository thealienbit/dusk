import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { api, type RuntimeReplace, type RuntimeStatusData, type WorktreeInfo } from "../api";
import { agreedProcesses, rowsToAsk, type ReplaceCommand, type ReplaceQuestion } from "./replaceExternal";

interface ActionResult {
  status: RuntimeStatusData;
  /** Something the user should know although the action succeeded. */
  notice?: string | null;
}

interface ReplacingAction {
  key: string;
  command: ReplaceCommand;
  service?: string;
  includeGroup?: boolean;
  /** Gets what the user agreed to stop, and the services they chose to skip. */
  run: (replace: RuntimeReplace, declined: ReadonlySet<string>) => Promise<ActionResult>;
}

interface RuntimeWorkspaceOptions {
  slug: string;
  /** Poll runtime status only while the Runtime panel is in use. */
  enabled: boolean;
}

/** Services, worktrees and the selected log for Runtime mode, shared by its panel and page. */
export function useRuntimeWorkspaceState({ slug, enabled }: RuntimeWorkspaceOptions) {
  const [status, setStatus] = useState<RuntimeStatusData | null>(null);
  const [worktreesByRepo, setWorktreesByRepo] = useState<Record<string, WorktreeInfo[]>>({});
  const [selectedLog, setSelectedLog] = useState("");
  const [filter, setFilter] = useState("");
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [question, setQuestion] = useState<ReplaceQuestion | null>(null);

  // Reset during render so one project's services never show under another
  const [loadedSlug, setLoadedSlug] = useState(slug);
  if (loadedSlug !== slug) {
    setLoadedSlug(slug);
    setStatus(null);
    setWorktreesByRepo({});
    setSelectedLog("");
    setFilter("");
    setBusyKey(null);
    setError(null);
    setQuestion(null);
  }

  const [tick, setTick] = useState(0);
  const refresh = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    if (!enabled || !slug) return;
    let active = true;
    setError(null);
    Promise.all([
      api.runtimeStatus(slug),
      api.projectWorktrees(slug).catch(() => ({ repos: {} })),
    ])
      .then(([st, wts]) => {
        if (!active) return;
        setStatus(st);
        setWorktreesByRepo(wts.repos || {});
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    const timer = window.setInterval(() => {
      api
        .runtimeStatus(slug)
        .then((st) => {
          if (active) setStatus(st);
        })
        .catch(() => {});
    }, 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [enabled, slug, tick]);

  // Start on the first service's log
  useEffect(() => {
    if (selectedLog || !status) return;
    if (status.services.length > 0) setSelectedLog(status.services[0].name);
    else if (status.infra.length > 0) setSelectedLog("infra");
  }, [status, selectedLog]);

  const slugRef = useRef(slug);
  slugRef.current = slug;

  const runAction = useCallback(
    async (key: string, action: () => Promise<ActionResult | null>) => {
      // A slow start or stop can finish after switching projects; drop its result then
      const isCurrent = () => slugRef.current === slug;
      setBusyKey(key);
      setError(null);
      try {
        const res = await action();
        if (res && isCurrent()) {
          setStatus(res.status);
          setError(res.notice ?? null);
        }
      } catch (err) {
        if (isCurrent()) setError((err as Error).message);
      } finally {
        if (isCurrent()) setBusyKey(null);
      }
    },
    [slug]
  );

  const answerRef = useRef<((agreed: Set<string> | null) => void) | null>(null);
  const answerQuestion = useCallback((agreed: Set<string> | null) => {
    setQuestion(null);
    answerRef.current?.(agreed);
    answerRef.current = null;
  }, []);

  // Leaving the project cancels an open question, so its command never runs
  useEffect(
    () => () => {
      answerRef.current?.(null);
      answerRef.current = null;
    },
    [slug]
  );

  /** Run a command that may need a port or worker slot held by something Dusk didn't start. */
  const runReplacing = useCallback(
    ({ key, command, service, includeGroup, run }: ReplacingAction) =>
      runAction(key, async () => {
        const { externals } = await api.runtimeExternals(slug, {
          service,
          beforeRestart: command !== "up",
          includeGroup,
        });
        const rows = rowsToAsk(command, externals);
        if (rows.length === 0) return run({}, new Set());
        if (slugRef.current !== slug) return null;
        const agreed = await new Promise<Set<string> | null>((resolve) => {
          answerRef.current = resolve;
          setQuestion({ command, rows });
        });
        if (!agreed) return null;
        const declined = rows.map((row) => row.service).filter((name) => !agreed.has(name));
        return run(agreedProcesses(rows, agreed), new Set(declined));
      }),
    [slug, runAction]
  );

  return useMemo(
    () => ({
      slug,
      status,
      setStatus,
      worktreesByRepo,
      selectedLog,
      setSelectedLog,
      filter,
      setFilter,
      busyKey,
      error,
      setError,
      refresh,
      runAction,
      runReplacing,
      question,
      answerQuestion,
    }),
    [
      slug,
      status,
      worktreesByRepo,
      selectedLog,
      filter,
      busyKey,
      error,
      refresh,
      runAction,
      runReplacing,
      question,
      answerQuestion,
    ]
  );
}

export type RuntimeWorkspace = ReturnType<typeof useRuntimeWorkspaceState>;

export const RuntimeWorkspaceContext = createContext<RuntimeWorkspace | null>(null);

export function useRuntimeWorkspace(): RuntimeWorkspace {
  const value = useContext(RuntimeWorkspaceContext);
  if (!value) throw new Error("useRuntimeWorkspace must be used inside a project");
  return value;
}
