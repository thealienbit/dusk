import { useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Ellipsis,
  FileCog,
  FileKey2,
  GitBranch,
  Play,
  RefreshCw,
  RotateCw,
  Square,
} from "lucide-react";
import type { RuntimeServiceRow } from "../../api";
import { useRuntimeActions } from "../../state/runtimeActions";
import { useRuntimeWorkspace } from "../../state/runtimeWorkspace";
import { RuntimeSetup } from "../RuntimeSetup";
import { PhoneHeader } from "./PhoneHeader";
import { PhoneSheet } from "./PhoneSheet";
import {
  phoneButton,
  phoneFooterBar,
  phoneGroup,
  phoneIconButton,
  phoneLabel,
  phoneMainButton,
  phoneRow,
  phoneRowIcon,
  phoneSelect,
} from "./styles";

const DOTS: Record<string, string> = { up: "bg-emerald-500", external: "bg-amber-500" };
const stateDot = (state: string) => DOTS[state] ?? "bg-neutral-400 dark:bg-neutral-600";

interface PhoneRuntimeProps {
  projectName: string;
  onBack: () => void;
  onOpenLog: () => void;
}

/** A project's services on a phone. */
export function PhoneRuntime({ projectName, onBack, onOpenLog }: PhoneRuntimeProps) {
  const runtime = useRuntimeWorkspace();
  const actions = useRuntimeActions();
  const [menuOpen, setMenuOpen] = useState(false);
  const { status, busyKey, error } = runtime;
  const busy = busyKey !== null;
  const { services = [], infra = [], shared_envs: envs = [] } = status ?? {};
  const notes = [...(status?.errors ?? []), ...(status?.warnings ?? [])];

  const openLog = (name: string) => {
    runtime.setSelectedLog(name);
    onOpenLog();
  };

  return (
    <>
      <PhoneHeader title="Runtime" subtitle={projectName} onBack={onBack}>
        <button
          type="button"
          onClick={runtime.refresh}
          aria-label="Refresh"
          className={phoneIconButton}
        >
          <RefreshCw className="h-5 w-5" />
        </button>
        {status?.configured && (
          <button
            type="button"
            onClick={() => setMenuOpen(true)}
            aria-label="Runtime menu"
            className={phoneIconButton}
          >
            <Ellipsis className="h-5 w-5" />
          </button>
        )}
      </PhoneHeader>

      {/* Above the list, so it shows whichever service was tapped */}
      {error && (
        <p
          role="alert"
          className="max-h-40 shrink-0 overflow-y-auto bg-rose-50 px-4 py-3 text-sm [overflow-wrap:anywhere] whitespace-pre-line text-rose-700 dark:bg-rose-950/30 dark:text-rose-300"
        >
          {error}
        </p>
      )}
      {status && !status.configured ? (
        <RuntimeSetup />
      ) : (
        <div className="min-h-0 flex-1 overflow-y-auto bg-neutral-50 pb-5 dark:bg-neutral-950">
          {notes.map((note) => (
            <p
              key={note}
              className="border-b border-neutral-200 px-4 py-3 text-sm [overflow-wrap:anywhere] text-amber-800 dark:border-neutral-800 dark:text-amber-300"
            >
              {note}
            </p>
          ))}
          {!status && !error && <p className="px-4 py-5 text-sm text-neutral-500">Loading…</p>}

          {status && <h2 className={phoneLabel}>Services</h2>}
          <ul className="space-y-2.5 px-3">
            {services.map((service) => (
              <ServiceCard key={service.name} service={service} onOpenLog={openLog} />
            ))}
          </ul>

          {infra.length > 0 && (
            <>
              <h2 className={phoneLabel}>Infrastructure</h2>
              <div className={phoneGroup}>
                {infra.map((item) => (
                  <button
                    key={item.name}
                    type="button"
                    onClick={() => openLog("infra")}
                    className={phoneRow}
                  >
                    <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${stateDot(item.state)}`} />
                    <span className="min-w-0 flex-1 truncate">{item.name}</span>
                    {item.port && (
                      <span className="font-mono text-sm text-neutral-500">:{item.port}</span>
                    )}
                    <ChevronRight className="h-4 w-4 shrink-0 text-neutral-400" />
                  </button>
                ))}
              </div>
            </>
          )}

          {envs.length > 0 && (
            <>
              <h2 className={phoneLabel}>Shared envs</h2>
              <div className={phoneGroup}>
                {envs.map((env) => (
                  <button
                    key={env.name}
                    type="button"
                    onClick={() => void runtime.openFile(env.name)}
                    className={phoneRow}
                  >
                    <FileKey2 className={phoneRowIcon} />
                    <span className="min-w-0 flex-1 truncate">{env.name}</span>
                    {!env.exists && <span className="text-sm text-neutral-500">missing</span>}
                    <ChevronRight className="h-4 w-4 shrink-0 text-neutral-400" />
                  </button>
                ))}
              </div>
              {envs.some((env) => !env.exists) && (
                <div className="px-3 pt-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={actions.createMissingEnvs}
                    className={`${phoneButton} w-full`}
                  >
                    Create the missing files
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      )}

      {status?.configured && (
        <div className={phoneFooterBar}>
          <button
            type="button"
            disabled={busy}
            onClick={actions.up}
            className={`${phoneMainButton} flex-1`}
          >
            <Play className="h-4 w-4" />
            {busyKey === "up" ? "Starting…" : "Up all"}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => actions.down(false)}
            className={`${phoneButton} flex-1`}
          >
            <Square className="h-4 w-4" />
            {busyKey === "down" ? "Stopping…" : "Down"}
          </button>
        </div>
      )}

      {menuOpen && (
        <PhoneSheet label="Runtime" onClose={() => setMenuOpen(false)}>
          <div className={phoneGroup}>
            <button
              type="button"
              onClick={() => {
                setMenuOpen(false);
                void runtime.openFile();
              }}
              className={phoneRow}
            >
              <FileCog className={phoneRowIcon} />
              Edit runtime.yaml
            </button>
            {infra.length > 0 && (
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setMenuOpen(false);
                  actions.down(true);
                }}
                className={phoneRow}
              >
                <Square className={phoneRowIcon} />
                Stop services and infrastructure
              </button>
            )}
          </div>
        </PhoneSheet>
      )}
    </>
  );
}

interface ServiceCardProps {
  service: RuntimeServiceRow;
  onOpenLog: (name: string) => void;
}

function ServiceCard({ service, onOpenLog }: ServiceCardProps) {
  const { status, busyKey, worktreesByRepo } = useRuntimeWorkspace();
  const actions = useRuntimeActions();
  const { name, state, port, external, switch_group: group, worktree } = service;
  const busy = busyKey !== null;
  const down = state === "DOWN";
  const worktrees = worktreesByRepo[service.source] ?? [];
  // Services that belong together, such as an API and its web page, can end up on two worktrees
  const splitGroup =
    group &&
    worktree &&
    status?.services.some((other) => other.switch_group === group && other.worktree !== worktree);

  const working = {
    [`restart:${name}`]: down ? "Starting…" : "Restarting…",
    [`stop:${name}`]: "Stopping…",
    [`switch:${name}`]: "Switching…",
  }[busyKey ?? ""];

  return (
    <li className="rounded-xl border border-neutral-200 bg-white px-3 pb-3 dark:border-neutral-800 dark:bg-neutral-900">
      <div className="flex items-center gap-2.5">
        <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${stateDot(state)}`} />
        <h3 className="truncate text-base font-semibold">{name}</h3>
        {port && (
          <a
            href={service.health_url || `http://localhost:${port}`}
            target="_blank"
            rel="noreferrer"
            aria-label={`Open ${name} on port ${port}`}
            className="flex min-h-12 shrink-0 items-center font-mono text-sm text-sky-700 dark:text-sky-400"
          >
            :{port}
          </a>
        )}
        <span role="status" className="shrink-0 text-[13px] text-neutral-500 dark:text-neutral-400">
          {working ?? (state === "up" ? "" : down ? "down" : state)}
        </span>
        <button
          type="button"
          onClick={() => onOpenLog(name)}
          aria-label={`Log of ${name}`}
          className="flex min-h-12 flex-1 items-center justify-end gap-0.5 text-[15px] text-neutral-600 dark:text-neutral-300"
        >
          Log
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>

      {external && (
        <p className="pb-2 text-[13px] [overflow-wrap:anywhere] text-amber-800 dark:text-amber-300">
          {external.reason}
        </p>
      )}

      <div className="relative">
        <GitBranch className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-neutral-400" />
        {worktrees.length > 1 ? (
          <>
            <select
              value={worktree || worktrees[0].path}
              disabled={busy}
              onChange={(e) => actions.switchWorktree(name, e.target.value)}
              aria-label={`Worktree for ${name}`}
              className={phoneSelect}
            >
              {worktrees.map((wt) => (
                <option key={wt.path} value={wt.path}>
                  {wt.branch || wt.name} ({wt.is_main ? "main" : wt.name})
                </option>
              ))}
            </select>
            <ChevronDown className="pointer-events-none absolute top-1/2 right-3 h-4 w-4 -translate-y-1/2 text-neutral-400" />
          </>
        ) : (
          <p className="truncate py-2 pl-10 text-[15px] text-neutral-600 dark:text-neutral-300">
            {service.source} · {service.branch || service.worktree_name || "default"}
          </p>
        )}
      </div>

      {splitGroup && (
        <button
          type="button"
          disabled={busy}
          onClick={() => actions.switchWorktree(name, worktree, true)}
          className={`${phoneButton} mt-2 w-full`}
        >
          <span className="truncate">Move all of {group} to this worktree</span>
        </button>
      )}

      <div className="mt-2 flex gap-2">
        <button
          type="button"
          disabled={busy}
          onClick={() => actions.restart(name)}
          aria-label={`${down ? "Start" : "Restart"} ${name}`}
          className={`${phoneButton} flex-1`}
        >
          {down ? <Play className="h-4 w-4" /> : <RotateCw className="h-4 w-4" />}
          {down ? "Start" : "Restart"}
        </button>
        <button
          type="button"
          disabled={busy || down}
          onClick={() => actions.stop(name)}
          aria-label={`Stop ${name}`}
          className={`${phoneButton} flex-1`}
        >
          <Square className="h-4 w-4" />
          Stop
        </button>
      </div>
    </li>
  );
}
