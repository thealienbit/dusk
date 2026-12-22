import { useEffect, useMemo, useState } from "react";
import { Check, Copy, FileKey2, GitBranch, RefreshCw, RotateCw, Square, X } from "lucide-react";
import { api, type RuntimeServiceRow } from "../../api";
import { subscribeDuskCommands } from "../../keybindings";
import { notStartedNotice } from "../../state/replaceExternal";
import { useRuntimeWorkspace } from "../../state/runtimeWorkspace";
import { panelHeader, panelIconButton, panelSelect, treeRow } from "./panelStyles";

function stateDot(state: string): string {
  if (state === "up") return "bg-emerald-500";
  if (state === "external") return "bg-amber-500";
  return "bg-neutral-400 dark:bg-neutral-600";
}

const rowButton =
  "inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-neutral-400 transition hover:bg-neutral-200/80 hover:text-neutral-900 disabled:opacity-40 dark:hover:bg-neutral-700 dark:hover:text-neutral-100";

interface RuntimePanelProps {
  focused: boolean;
  /** Action errors are shown here when the Runtime page isn't the one on screen. */
  showError: boolean;
  onOpenLog: () => void;
}

/** Side panel content for Runtime mode: services, infrastructure and shared envs. */
export function RuntimePanel({ focused, showError, onOpenLog }: RuntimePanelProps) {
  const runtime = useRuntimeWorkspace();
  const { slug, status, selectedLog, setSelectedLog, busyKey, runAction, runReplacing, filter } =
    runtime;
  const [cursor, setCursor] = useState<string | null>(null);
  const [copiedEnv, setCopiedEnv] = useState<string | null>(null);
  const [editingEnv, setEditingEnv] = useState<{
    name: string;
    path: string;
    content: string;
  } | null>(null);
  const [savingEnv, setSavingEnv] = useState(false);
  const [envError, setEnvError] = useState<string | null>(null);

  const query = filter.trim().toLowerCase();
  const services = useMemo(
    () => (status?.services || []).filter((svc) => svc.name.toLowerCase().includes(query)),
    [status, query]
  );
  const infra = useMemo(
    () => (status?.infra || []).filter((inf) => inf.name.toLowerCase().includes(query)),
    [status, query]
  );
  const envs = useMemo(
    () => (status?.shared_envs || []).filter((env) => env.name.toLowerCase().includes(query)),
    [status, query]
  );

  const openLog = (name: string) => {
    setSelectedLog(name);
    setCursor(name);
    onOpenLog();
  };

  // Keyboard navigation while the side panel has focus
  useEffect(() => {
    if (!focused) return;
    const rows = [...services.map((svc) => svc.name), ...(infra.length > 0 ? ["infra"] : [])];
    return subscribeDuskCommands((cmd) => {
      if (rows.length === 0) return;
      const index = Math.max(0, rows.indexOf(cursor || selectedLog));
      if (cmd.type === "tree:move") {
        setCursor(rows[Math.max(0, Math.min(rows.length - 1, index + cmd.delta))]);
      } else if (cmd.type === "scroll:edge") {
        setCursor(rows[cmd.edge === "top" ? 0 : rows.length - 1]);
      } else if (cmd.type === "tree:open") {
        setSelectedLog(rows[index]);
        onOpenLog();
      }
    });
  }, [focused, services, infra, cursor, selectedLog, setSelectedLog, onOpenLog]);

  const switchWorktree = (svc: RuntimeServiceRow, worktree: string, group = false) =>
    void runReplacing({
      key: `switch:${svc.name}`,
      command: "switch",
      service: svc.name,
      includeGroup: group,
      run: async (replace) => {
        const res = await api.runtimeSwitch(slug, svc.name, { worktree, include_group: group, replace });
        return { status: res.status, notice: notStartedNotice(res.switched) };
      },
    });

  const openEnv = async (name: string) => {
    setEnvError(null);
    try {
      const res = await api.runtimeEnvRead(slug, name);
      setEditingEnv({ name: res.name, path: res.path, content: res.content });
    } catch (err) {
      runtime.setError((err as Error).message);
    }
  };

  const saveEnv = async () => {
    if (!editingEnv) return;
    setSavingEnv(true);
    setEnvError(null);
    try {
      const res = await api.runtimeEnvWrite(slug, editingEnv.name, editingEnv.content);
      runtime.setStatus(res.status);
      setEditingEnv(null);
    } catch (err) {
      setEnvError((err as Error).message);
    } finally {
      setSavingEnv(false);
    }
  };

  const copyEnvPath = (name: string, path: string) => {
    navigator.clipboard?.writeText(path).catch(() => {});
    setCopiedEnv(name);
    window.setTimeout(() => setCopiedEnv((cur) => (cur === name ? null : cur)), 1400);
  };

  const error = showError && runtime.error && (
    <p className="mx-1 mt-2 rounded-md border border-rose-200 bg-rose-50 px-2 py-1.5 text-xs break-words whitespace-pre-line text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
      {runtime.error}
    </p>
  );

  return (
    <>
      <div data-panel-scroll className="min-h-0 flex-1 overflow-y-auto px-1.5 pb-3">
        {error}
        {status && !status.configured && (
          <p className="px-2 py-6 text-center text-xs leading-relaxed text-neutral-400">
            No services yet. Add <code className="font-mono">_meta/runtime.yaml</code> to the vault.
          </p>
        )}

        {status?.configured && (
          <section>
            <div className={`${panelHeader} !px-1.5`}>
              <span>Services</span>
              <button
                type="button"
                onClick={runtime.refresh}
                title="Refresh runtime status"
                aria-label="Refresh runtime status"
                className={panelIconButton}
              >
                <RefreshCw className="h-3.5 w-3.5" />
              </button>
            </div>
            {services.length === 0 && (
              <p className="px-2 py-2 text-xs text-neutral-400">
                {query ? "No matching services" : "No services in the manifest"}
              </p>
            )}
            <ul className="space-y-1">
              {services.map((svc) => {
                const worktrees = runtime.worktreesByRepo[svc.source] || [];
                const busy = busyKey?.endsWith(`:${svc.name}`) || false;
                const active = selectedLog === svc.name;
                return (
                  <li
                    key={svc.name}
                    className={`${treeRow({
                      active,
                      cursor: focused && cursor === svc.name,
                    })} !block !p-0`}
                  >
                    <div className="flex items-center pr-1">
                      <button
                        type="button"
                        onClick={() => openLog(svc.name)}
                        aria-current={active ? "true" : undefined}
                        title={`${svc.name} (${svc.state})`}
                        className="flex min-w-0 flex-1 items-center gap-2 py-1.5 pl-2 text-left"
                      >
                        <span className={`h-2 w-2 shrink-0 rounded-full ${stateDot(svc.state)}`} />
                        <span className="truncate">{svc.name}</span>
                        <span className="shrink-0 text-[10.5px] font-normal text-neutral-400">
                          {svc.state === "DOWN" ? "down" : svc.state}
                        </span>
                      </button>
                      {svc.port && (
                        <a
                          href={svc.health_url || `http://localhost:${svc.port}`}
                          target="_blank"
                          rel="noreferrer"
                          title={`Open ${svc.name} in a new tab`}
                          className="mr-1 shrink-0 font-mono text-[11px] font-normal text-sky-600 hover:underline dark:text-sky-400"
                        >
                          :{svc.port}
                        </a>
                      )}
                      <button
                        type="button"
                        disabled={busyKey !== null}
                        onClick={() =>
                          void runReplacing({
                            key: `restart:${svc.name}`,
                            command: "restart",
                            service: svc.name,
                            run: async (replace) => {
                              const res = await api.runtimeRestart(slug, svc.name, replace);
                              return { status: res.status, notice: notStartedNotice([res.start]) };
                            },
                          })
                        }
                        title={`Restart ${svc.name}`}
                        aria-label={`Restart ${svc.name}`}
                        className={rowButton}
                      >
                        <RotateCw className={`h-3 w-3 ${busy ? "animate-spin" : ""}`} />
                      </button>
                      <button
                        type="button"
                        disabled={busyKey !== null || svc.state === "DOWN"}
                        onClick={() =>
                          void runAction(`stop:${svc.name}`, () => api.runtimeStop(slug, svc.name))
                        }
                        title={`Stop ${svc.name}`}
                        aria-label={`Stop ${svc.name}`}
                        className={rowButton}
                      >
                        <Square className="h-3 w-3" />
                      </button>
                    </div>
                    {svc.external && (
                      <p
                        title={svc.external.reason}
                        className="truncate pr-2 pb-0.5 pl-6 text-[11px] font-normal text-amber-700 dark:text-amber-400"
                      >
                        {svc.external.container
                          ? `Container ${svc.external.container} has the port`
                          : `Not started by Dusk${
                              svc.external.processes[0] ? ` (pid ${svc.external.processes[0].pid})` : ""
                            }`}
                      </p>
                    )}
                    <div className="flex items-center gap-1.5 pr-2 pb-1.5 pl-6 font-normal">
                      <GitBranch className="h-3 w-3 shrink-0 text-neutral-400" />
                      {worktrees.length > 1 ? (
                        <select
                          value={svc.worktree || worktrees[0].path}
                          disabled={busyKey !== null}
                          onChange={(e) => switchWorktree(svc, e.target.value)}
                          aria-label={`Worktree for ${svc.name}`}
                          className={`${panelSelect} !py-0.5 font-mono text-[11px]`}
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
                          onClick={() => switchWorktree(svc, svc.worktree!, true)}
                          title={`Move the whole '${svc.switch_group}' group to this worktree`}
                          className="shrink-0 rounded px-1 py-0.5 font-mono text-[10px] text-neutral-500 transition hover:bg-neutral-200/80 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-700 dark:hover:text-neutral-100"
                        >
                          +group
                        </button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          </section>
        )}

        {infra.length > 0 && (
          <section className="mt-2">
            <div className={`${panelHeader} !px-1.5`}>Infrastructure</div>
            <ul className="space-y-px">
              {infra.map((inf) => (
                <li key={inf.name}>
                  <button
                    type="button"
                    onClick={() => openLog("infra")}
                    title={`${inf.name} (${inf.state}), opens infra.log`}
                    className={`${treeRow({
                      active: selectedLog === "infra",
                      cursor: focused && cursor === "infra",
                    })} gap-2 pl-2`}
                  >
                    <span className={`h-2 w-2 shrink-0 rounded-full ${stateDot(inf.state)}`} />
                    <span className="min-w-0 flex-1 truncate">{inf.name}</span>
                    {inf.port && (
                      <span className="font-mono text-[11px] font-normal text-neutral-400">
                        :{inf.port}
                      </span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}

        {envs.length > 0 && (
          <section className="mt-2">
            <div className={`${panelHeader} !px-1.5`}>
              <span>Shared envs</span>
              {envs.some((env) => !env.exists) && (
                <button
                  type="button"
                  disabled={busyKey !== null}
                  onClick={() => void runAction("init-env", () => api.runtimeEnvsInit(slug))}
                  className="rounded px-1.5 py-0.5 text-[10.5px] tracking-normal text-neutral-600 normal-case transition hover:bg-neutral-200/70 dark:text-neutral-300 dark:hover:bg-neutral-800"
                >
                  Create missing
                </button>
              )}
            </div>
            <ul className="space-y-px">
              {envs.map((env) => (
                <li key={env.name} className={`${treeRow({})} !py-0 !pr-1`}>
                  <button
                    type="button"
                    onClick={() => void openEnv(env.name)}
                    title={`Edit ${env.name}`}
                    className="flex min-w-0 flex-1 items-center gap-2 py-1 pl-2 text-left"
                  >
                    <FileKey2 className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                    <span className="min-w-0 flex-1 truncate">{env.name}</span>
                    <span className="shrink-0 font-mono text-[10.5px] text-neutral-400">
                      {env.exists ? `${env.key_count} ${env.key_count === 1 ? "key" : "keys"}` : "missing"}
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => copyEnvPath(env.name, env.path)}
                    title={`Copy path: ${env.path}`}
                    aria-label={`Copy path of ${env.name}`}
                    className={rowButton}
                  >
                    {copiedEnv === env.name ? (
                      <Check className="h-3 w-3 text-emerald-500" />
                    ) : (
                      <Copy className="h-3 w-3" />
                    )}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>

      {editingEnv && (
        <div
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setEditingEnv(null);
          }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-xs"
        >
          <div
            role="dialog"
            aria-label={`Edit ${editingEnv.name}`}
            className="flex w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-neutral-200 bg-white shadow-2xl dark:border-neutral-800 dark:bg-neutral-950"
          >
            <div className="flex items-center justify-between border-b border-neutral-200 px-4 py-3 dark:border-neutral-800">
              <div className="min-w-0">
                <h3 className="font-mono text-xs font-semibold text-neutral-950 dark:text-neutral-50">
                  {editingEnv.name}
                </h3>
                <p className="truncate font-mono text-[10.5px] text-neutral-400">
                  {editingEnv.path} (local only, shared across all worktrees)
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditingEnv(null)}
                aria-label="Close"
                className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-neutral-400 hover:bg-neutral-100 hover:text-neutral-800 dark:hover:bg-neutral-800"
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
              aria-label={`${editingEnv.name} contents`}
              className="w-full resize-none bg-neutral-50 p-4 font-mono text-xs text-neutral-900 focus:outline-none dark:bg-neutral-900 dark:text-neutral-100"
            />
            <div className="flex items-center justify-end gap-2 border-t border-neutral-200 px-4 py-2.5 dark:border-neutral-800">
              {envError && (
                <p className="mr-auto text-xs text-rose-600 dark:text-rose-400">{envError}</p>
              )}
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
                onClick={() => void saveEnv()}
                className="rounded-md bg-neutral-900 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-neutral-800 disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-950"
              >
                {savingEnv ? "Saving…" : "Save"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
