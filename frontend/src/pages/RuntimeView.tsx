import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import {
  AlertTriangle,
  Check,
  Copy,
  FileKey2,
  GitBranch,
  Play,
  RefreshCw,
  RotateCw,
  Search,
  Server,
  Sparkles,
  Square,
  Terminal,
  X,
} from "lucide-react";
import {
  api,
  type RuntimeServiceRow,
  type RuntimeStatusData,
  type WorktreeInfo,
} from "../api";
import { dispatchDuskCommand } from "../keybindings";

function stateDotClass(state: string) {
  if (state === "up") return "bg-emerald-500";
  if (state === "external") return "bg-amber-500";
  return "bg-neutral-400 dark:bg-neutral-600";
}

export function RuntimeView() {
  const { slug = "" } = useParams();

  const [status, setStatus] = useState<RuntimeStatusData | null>(null);
  const [worktreesByRepo, setWorktreesByRepo] = useState<Record<string, WorktreeInfo[]>>({});
  const [selectedLog, setSelectedLog] = useState<string>("");
  const [logLines, setLogLines] = useState<string[]>([]);
  const [logPath, setLogPath] = useState<string>("");
  const [logFilter, setLogFilter] = useState("");
  const [followLogs, setFollowLogs] = useState(true);

  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copiedPath, setCopiedPath] = useState<string | null>(null);

  // Shared env editor modal
  const [editingEnv, setEditingEnv] = useState<{
    name: string;
    path: string;
    content: string;
  } | null>(null);
  const [savingEnv, setSavingEnv] = useState(false);

  const logBottomRef = useRef<HTMLDivElement | null>(null);

  const loadAll = useCallback(async () => {
    if (!slug) return;
    setError(null);
    try {
      const [st, wts] = await Promise.all([
        api.runtimeStatus(slug),
        api.projectWorktrees(slug).catch(() => ({ repos: {} })),
      ]);
      setStatus(st);
      setWorktreesByRepo(wts.repos || {});
      setSelectedLog((cur) => {
        if (cur) return cur;
        if (st.services.length > 0) return st.services[0].name;
        if (st.infra.length > 0) return "infra";
        return "";
      });
    } catch (err) {
      setError((err as Error).message);
    }
  }, [slug]);

  useEffect(() => {
    void loadAll();
    const timer = window.setInterval(() => {
      api
        .runtimeStatus(slug)
        .then((st) => setStatus(st))
        .catch(() => {});
    }, 5000);
    return () => window.clearInterval(timer);
  }, [slug, loadAll]);

  // Live SSE log stream for selected service / infra
  useEffect(() => {
    if (!slug || !selectedLog) {
      setLogLines([]);
      setLogPath("");
      return;
    }
    const es = new EventSource(
      `/api/projects/${encodeURIComponent(slug)}/runtime/logs/${encodeURIComponent(
        selectedLog
      )}/stream?lines=300`
    );
    const onInit = (ev: MessageEvent) => {
      try {
        const data = JSON.parse(ev.data);
        setLogLines(Array.isArray(data.lines) ? data.lines : []);
        if (data.path) setLogPath(data.path);
      } catch {
        // ignore
      }
    };
    const onChunk = (ev: MessageEvent) => {
      try {
        const data = JSON.parse(ev.data);
        if (Array.isArray(data.lines) && data.lines.length > 0) {
          setLogLines((prev) => [...prev, ...data.lines].slice(-2000));
        }
      } catch {
        // ignore
      }
    };
    es.addEventListener("init", onInit);
    es.addEventListener("chunk", onChunk);
    return () => {
      es.removeEventListener("init", onInit);
      es.removeEventListener("chunk", onChunk);
      es.close();
    };
  }, [slug, selectedLog]);

  useEffect(() => {
    if (followLogs) {
      logBottomRef.current?.scrollIntoView({ behavior: "auto" });
    }
  }, [logLines, followLogs]);

  const filteredLines = useMemo(() => {
    const q = logFilter.trim().toLowerCase();
    if (!q) return logLines;
    return logLines.filter((l) => l.toLowerCase().includes(q));
  }, [logLines, logFilter]);

  const runAction = async (key: string, fn: () => Promise<{ status: RuntimeStatusData }>) => {
    setBusyKey(key);
    setError(null);
    try {
      const res = await fn();
      setStatus(res.status);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusyKey(null);
    }
  };

  const handleCopy = (text: string, id: string) => {
    navigator.clipboard?.writeText(text).catch(() => {});
    setCopiedPath(id);
    window.setTimeout(() => setCopiedPath((cur) => (cur === id ? null : cur)), 1400);
  };

  const handleOpenEnvEditor = async (envName: string) => {
    try {
      const res = await api.runtimeEnvRead(slug, envName);
      setEditingEnv({ name: res.name, path: res.path, content: res.content });
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const handleSaveEnv = async () => {
    if (!editingEnv) return;
    setSavingEnv(true);
    try {
      const res = await api.runtimeEnvWrite(slug, editingEnv.name, editingEnv.content);
      setStatus(res.status);
      setEditingEnv(null);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSavingEnv(false);
    }
  };

  const handleSwitchWorktree = (svc: RuntimeServiceRow, wtPath: string, includeGroup = false) => {
    void runAction(`switch:${svc.name}`, () =>
      api.runtimeSwitch(slug, svc.name, { worktree: wtPath, include_group: includeGroup })
    );
  };

  const insertScaffoldPrompt = () => {
    const prompt = `Inspect the linked source repositories for project "${slug}" and create _meta/runtime.yaml (using Dusk runtime manifest schema: shared envs/venvs, infra, and services with source, workdir, command, port, health_url, links). Then tell me which shared .env files to populate and the \`dusk run up\` command to start the stack.`;
    dispatchDuskCommand({ type: "pane:focus", pane: "terminal" });
    window.setTimeout(() => {
      dispatchDuskCommand({
        type: "terminal:send",
        text: prompt,
        toast: "Inserted runtime manifest setup prompt",
      });
    }, 120);
  };

  if (!status && !error) {
    return (
      <div className="flex flex-1 items-center justify-center text-xs text-neutral-400">
        Loading runtime status…
      </div>
    );
  }

  if (status && !status.configured) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
        <div className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-neutral-200 bg-neutral-50 text-neutral-500 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-400">
          <Server className="h-5 w-5" />
        </div>
        <h2 className="mt-4 text-sm font-semibold text-neutral-900 dark:text-neutral-100">
          No local runtime configured yet
        </h2>
        <p className="mt-1.5 max-w-md text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
          Add <code className="font-mono">_meta/runtime.yaml</code> to your vault to declare
          services, shared <code className="font-mono">.env</code> files (stored locally under{" "}
          <code className="font-mono">~/.dusk/runtime/{slug}/env/</code>), and per-service git
          worktree switching.
        </p>
        <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
          <button
            type="button"
            onClick={insertScaffoldPrompt}
            className="inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-950 dark:hover:bg-neutral-200"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Ask Agent to Scaffold runtime.yaml
          </button>
          <button
            type="button"
            onClick={() => void loadAll()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-200 bg-white px-3 py-2 text-xs font-medium text-neutral-700 transition hover:bg-neutral-50 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:bg-neutral-800"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Re-check
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 overflow-hidden">
      {/* Left pane: controls, infra, services + worktree switcher, shared envs */}
      <div className="flex w-[400px] shrink-0 flex-col border-r border-neutral-200 bg-neutral-50/40 dark:border-neutral-800 dark:bg-neutral-950/60">
        <div className="border-b border-neutral-200/80 px-4 py-3 dark:border-neutral-800/80">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h1 className="text-sm font-semibold text-neutral-950 dark:text-neutral-50">
                Local Runtime
              </h1>
              <p className="font-mono text-[10.5px] text-neutral-400">
                dusk run up · switch · logs
              </p>
            </div>
            <button
              type="button"
              onClick={() => void loadAll()}
              title="Refresh runtime status"
              className="inline-flex h-7 w-7 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-200/60 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              disabled={busyKey !== null}
              onClick={() => void runAction("up", () => api.runtimeUp(slug))}
              className="inline-flex items-center gap-1 rounded-md bg-neutral-900 px-2.5 py-1.5 text-xs font-medium text-white transition hover:bg-neutral-800 disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-950 dark:hover:bg-neutral-200"
            >
              <Play className="h-3 w-3" />
              {busyKey === "up" ? "Starting…" : "Up All"}
            </button>
            <button
              type="button"
              disabled={busyKey !== null}
              onClick={() => void runAction("down", () => api.runtimeDown(slug, false))}
              className="inline-flex items-center gap-1 rounded-md border border-neutral-200 bg-white px-2.5 py-1.5 text-xs font-medium text-neutral-700 transition hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:bg-neutral-800"
            >
              <Square className="h-3 w-3" />
              {busyKey === "down" ? "Stopping…" : "Down"}
            </button>
            {status && status.infra.length > 0 && (
              <button
                type="button"
                disabled={busyKey !== null}
                onClick={() => void runAction("down-infra", () => api.runtimeDown(slug, true))}
                className="inline-flex items-center gap-1 rounded-md border border-neutral-200 bg-white px-2.5 py-1.5 text-xs text-neutral-500 transition hover:border-rose-300 hover:text-rose-600 disabled:opacity-50 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-400 dark:hover:border-rose-900 dark:hover:text-rose-400"
              >
                Down + Infra
              </button>
            )}
          </div>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-4">
          {error && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
              {error}
            </div>
          )}

          {status && (status.errors.length > 0 || status.warnings.length > 0) && (
            <div className="space-y-1.5">
              {status.errors.map((e, i) => (
                <div
                  key={`err-${i}`}
                  className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300"
                >
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>{e}</span>
                </div>
              ))}
              {status.warnings.map((w, i) => (
                <div
                  key={`warn-${i}`}
                  className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-900/40 dark:bg-amber-950/25 dark:text-amber-300"
                >
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>{w}</span>
                </div>
              ))}
            </div>
          )}

          {/* Infra */}
          {status && status.infra.length > 0 && (
            <section>
              <div className="mb-2 flex items-center justify-between">
                <h2 className="text-[11px] font-semibold tracking-wider text-neutral-400 uppercase">
                  Infra
                </h2>
                <button
                  type="button"
                  onClick={() => setSelectedLog("infra")}
                  className={`font-mono text-[10.5px] transition ${
                    selectedLog === "infra"
                      ? "font-semibold text-neutral-900 dark:text-neutral-100"
                      : "text-neutral-400 hover:text-neutral-700 dark:hover:text-neutral-200"
                  }`}
                >
                  infra.log
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {status.infra.map((inf) => (
                  <button
                    key={inf.name}
                    type="button"
                    onClick={() => setSelectedLog("infra")}
                    className="inline-flex items-center gap-1.5 rounded-md border border-neutral-200 bg-white px-2.5 py-1 text-xs text-neutral-800 transition hover:border-neutral-300 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-200"
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${stateDotClass(inf.state)}`} />
                    <span className="font-mono font-medium">{inf.name}</span>
                    {inf.port && <span className="font-mono text-[10px] text-neutral-400">:{inf.port}</span>}
                  </button>
                ))}
              </div>
            </section>
          )}

          {/* Services */}
          {status && (
            <section>
              <h2 className="mb-2 text-[11px] font-semibold tracking-wider text-neutral-400 uppercase">
                Services ({status.services.length})
              </h2>
              <div className="space-y-2">
                {status.services.map((svc) => {
                  const isSelected = selectedLog === svc.name;
                  const worktrees = worktreesByRepo[svc.source] || [];
                  const isBusy =
                    busyKey === `restart:${svc.name}` ||
                    busyKey === `stop:${svc.name}` ||
                    busyKey === `switch:${svc.name}`;
                  return (
                    <div
                      key={svc.name}
                      onClick={() => setSelectedLog(svc.name)}
                      className={`cursor-pointer rounded-xl border p-3 transition ${
                        isSelected
                          ? "border-neutral-900 bg-white shadow-2xs dark:border-neutral-400 dark:bg-neutral-900"
                          : "border-neutral-200 bg-white/80 hover:border-neutral-300 dark:border-neutral-800 dark:bg-neutral-900/50 dark:hover:border-neutral-700"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex min-w-0 items-center gap-2">
                          <span
                            className={`h-2 w-2 shrink-0 rounded-full ${stateDotClass(svc.state)}`}
                          />
                          <span className="truncate font-mono text-xs font-semibold text-neutral-950 dark:text-neutral-50">
                            {svc.name}
                          </span>
                          <span className="rounded bg-neutral-100 px-1.5 py-0.5 font-mono text-[10px] text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400">
                            {svc.state}
                          </span>
                          {svc.port && (
                            <a
                              href={svc.health_url || `http://localhost:${svc.port}`}
                              target="_blank"
                              rel="noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="font-mono text-[11px] text-sky-600 hover:underline dark:text-sky-400"
                            >
                              :{svc.port}
                            </a>
                          )}
                        </div>

                        <div
                          className="flex shrink-0 items-center gap-1"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <button
                            type="button"
                            disabled={busyKey !== null}
                            onClick={() =>
                              void runAction(`restart:${svc.name}`, () =>
                                api.runtimeRestart(slug, svc.name)
                              )
                            }
                            title={`Restart ${svc.name}`}
                            className="inline-flex h-6 w-6 items-center justify-center rounded border border-neutral-200 bg-white text-neutral-600 transition hover:bg-neutral-100 disabled:opacity-40 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-300 dark:hover:bg-neutral-800"
                          >
                            <RotateCw className={`h-3 w-3 ${isBusy ? "animate-spin" : ""}`} />
                          </button>
                          <button
                            type="button"
                            disabled={busyKey !== null || svc.state === "DOWN"}
                            onClick={() =>
                              void runAction(`stop:${svc.name}`, () =>
                                api.runtimeStop(slug, svc.name)
                              )
                            }
                            title={`Stop ${svc.name}`}
                            className="inline-flex h-6 w-6 items-center justify-center rounded border border-neutral-200 bg-white text-neutral-600 transition hover:border-rose-300 hover:text-rose-600 disabled:opacity-40 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-300 dark:hover:border-rose-900 dark:hover:text-rose-400"
                          >
                            <Square className="h-3 w-3" />
                          </button>
                        </div>
                      </div>

                      {/* Worktree switcher row */}
                      <div
                        className="mt-2.5 flex items-center gap-1.5"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <GitBranch className="h-3 w-3 shrink-0 text-neutral-400" />
                        {worktrees.length > 1 ? (
                          <select
                            value={svc.worktree || worktrees[0].path}
                            disabled={busyKey !== null}
                            onChange={(e) => handleSwitchWorktree(svc, e.target.value, false)}
                            aria-label={`Worktree for ${svc.name}`}
                            className="min-w-0 flex-1 rounded-md border border-neutral-200 bg-neutral-50 px-2 py-1 font-mono text-[11px] text-neutral-800 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-950 dark:text-neutral-200"
                          >
                            {worktrees.map((wt) => (
                              <option key={wt.path} value={wt.path}>
                                {wt.branch || wt.name} ({wt.is_main ? "main" : wt.name})
                              </option>
                            ))}
                          </select>
                        ) : (
                          <span className="truncate font-mono text-[11px] text-neutral-500">
                            {svc.source} · {svc.branch || svc.worktree_name || "default"}
                          </span>
                        )}
                        {svc.switch_group && worktrees.length > 1 && svc.worktree && (
                          <button
                            type="button"
                            disabled={busyKey !== null}
                            onClick={() => handleSwitchWorktree(svc, svc.worktree!, true)}
                            title={`Sync entire '${svc.switch_group}' group to this worktree`}
                            className="shrink-0 rounded border border-neutral-200 bg-neutral-50 px-1.5 py-0.5 font-mono text-[10px] text-neutral-500 transition hover:border-neutral-400 hover:text-neutral-900 dark:border-neutral-800 dark:bg-neutral-950 dark:text-neutral-400 dark:hover:text-neutral-100"
                          >
                            +group
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* Shared Envs */}
          {status && status.shared_envs.length > 0 && (
            <section>
              <div className="mb-2 flex items-center justify-between">
                <h2 className="text-[11px] font-semibold tracking-wider text-neutral-400 uppercase">
                  Shared Envs (Local Only)
                </h2>
                {status.shared_envs.some((e) => !e.exists) && (
                  <button
                    type="button"
                    disabled={busyKey !== null}
                    onClick={() => void runAction("init-env", () => api.runtimeEnvsInit(slug))}
                    className="rounded border border-neutral-200 bg-white px-2 py-0.5 text-[10.5px] font-medium text-neutral-700 hover:bg-neutral-100 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300"
                  >
                    Init Missing
                  </button>
                )}
              </div>
              <div className="divide-y divide-neutral-200/80 rounded-xl border border-neutral-200 bg-white dark:divide-neutral-800 dark:border-neutral-800 dark:bg-neutral-900/50">
                {status.shared_envs.map((envRow) => (
                  <div key={envRow.name} className="flex items-center justify-between gap-2 px-3 py-2">
                    <div className="flex min-w-0 items-center gap-2">
                      <FileKey2 className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                      <div className="min-w-0">
                        <div className="truncate font-mono text-xs font-medium text-neutral-900 dark:text-neutral-100">
                          {envRow.name}
                        </div>
                        <div className="font-mono text-[10px] text-neutral-400">
                          {envRow.exists ? `${envRow.key_count} keys` : "missing"}
                        </div>
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      <button
                        type="button"
                        onClick={() => handleCopy(envRow.path, envRow.name)}
                        title={`Copy path: ${envRow.path}`}
                        className="inline-flex h-6 w-6 items-center justify-center rounded text-neutral-400 hover:bg-neutral-100 hover:text-neutral-800 dark:hover:bg-neutral-800 dark:hover:text-neutral-200"
                      >
                        {copiedPath === envRow.name ? (
                          <Check className="h-3 w-3 text-emerald-500" />
                        ) : (
                          <Copy className="h-3 w-3" />
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleOpenEnvEditor(envRow.name)}
                        className="rounded border border-neutral-200 px-2 py-0.5 text-[11px] font-medium text-neutral-600 transition hover:bg-neutral-100 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                      >
                        Edit
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      </div>

      {/* Right pane: Live streaming service log viewer */}
      <div className="flex min-w-0 flex-1 flex-col bg-neutral-950 text-neutral-100">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-800 px-4 py-2.5">
          <div className="flex min-w-0 items-center gap-2">
            <Terminal className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
            <span className="font-mono text-xs font-semibold text-neutral-100">
              {selectedLog ? `${selectedLog}.log` : "Logs"}
            </span>
            {logPath && (
              <span className="hidden truncate font-mono text-[10.5px] text-neutral-500 xl:inline">
                {logPath}
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-2 h-3 w-3 -translate-y-1/2 text-neutral-500" />
              <input
                type="search"
                value={logFilter}
                onChange={(e) => setLogFilter(e.target.value)}
                placeholder="Filter logs…"
                className="w-44 rounded-md border border-neutral-800 bg-neutral-900 py-1 pr-2 pl-7 font-mono text-[11px] text-neutral-200 placeholder:text-neutral-500 focus:border-neutral-600 focus:outline-none"
              />
            </div>

            <label className="flex cursor-pointer items-center gap-1.5 text-[11px] text-neutral-400 select-none">
              <input
                type="checkbox"
                checked={followLogs}
                onChange={(e) => setFollowLogs(e.target.checked)}
                className="h-3 w-3 accent-neutral-200"
              />
              Follow
            </label>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-4 font-mono text-[12px] leading-relaxed">
          {filteredLines.length === 0 ? (
            <p className="text-xs text-neutral-500">
              {logLines.length === 0
                ? "No log output yet. Start the service via `dusk run up` or the Up All button."
                : "No lines match the current filter."}
            </p>
          ) : (
            <pre className="whitespace-pre-wrap break-words text-neutral-200">
              {filteredLines.join("\n")}
            </pre>
          )}
          <div ref={logBottomRef} />
        </div>
      </div>

      {/* Shared .env editor modal (strictly local ~/.dusk/runtime/<slug>/env/) */}
      {editingEnv && (
        <div
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setEditingEnv(null);
          }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-xs"
        >
          <div className="flex w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-neutral-200 bg-white shadow-2xl dark:border-neutral-800 dark:bg-neutral-950">
            <div className="flex items-center justify-between border-b border-neutral-200 px-4 py-3 dark:border-neutral-800">
              <div>
                <h3 className="font-mono text-xs font-semibold text-neutral-950 dark:text-neutral-50">
                  {editingEnv.name}
                </h3>
                <p className="font-mono text-[10.5px] text-neutral-400">
                  {editingEnv.path} (local only, chmod 600 — shared across all worktrees)
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditingEnv(null)}
                className="inline-flex h-7 w-7 items-center justify-center rounded-md text-neutral-400 hover:bg-neutral-100 hover:text-neutral-800 dark:hover:bg-neutral-800"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <textarea
              value={editingEnv.content}
              onChange={(e) =>
                setEditingEnv((cur) => (cur ? { ...cur, content: e.target.value } : null))
              }
              rows={16}
              spellCheck={false}
              className="w-full resize-none bg-neutral-50 p-4 font-mono text-xs text-neutral-900 focus:outline-none dark:bg-neutral-900 dark:text-neutral-100"
            />
            <div className="flex items-center justify-end gap-2 border-t border-neutral-200 px-4 py-2.5 dark:border-neutral-800">
              <button
                type="button"
                onClick={() => setEditingEnv(null)}
                className="rounded-md border border-neutral-200 px-3 py-1.5 text-xs text-neutral-600 hover:bg-neutral-100 dark:border-neutral-800 dark:text-neutral-300 dark:hover:bg-neutral-800"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={savingEnv}
                onClick={() => void handleSaveEnv()}
                className="rounded-md bg-neutral-900 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-neutral-800 disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-950"
              >
                {savingEnv ? "Saving…" : "Save .env"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
