import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { api, type RuntimeStatusData, type WorktreeInfo } from "../api";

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
    async (key: string, action: () => Promise<{ status: RuntimeStatusData }>) => {
      // A slow start or stop can finish after switching projects; drop its result then
      const isCurrent = () => slugRef.current === slug;
      setBusyKey(key);
      setError(null);
      try {
        const res = await action();
        if (isCurrent()) setStatus(res.status);
      } catch (err) {
        if (isCurrent()) setError((err as Error).message);
      } finally {
        if (isCurrent()) setBusyKey(null);
      }
    },
    [slug]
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
    }),
    [slug, status, worktreesByRepo, selectedLog, filter, busyKey, error, refresh, runAction]
  );
}

export type RuntimeWorkspace = ReturnType<typeof useRuntimeWorkspaceState>;

export const RuntimeWorkspaceContext = createContext<RuntimeWorkspace | null>(null);

export function useRuntimeWorkspace(): RuntimeWorkspace {
  const value = useContext(RuntimeWorkspaceContext);
  if (!value) throw new Error("useRuntimeWorkspace must be used inside a project");
  return value;
}
