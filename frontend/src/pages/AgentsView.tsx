import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Pencil, Play, Plus, RotateCcw, Square, Trash2 } from "lucide-react";
import {
  api,
  ApiError,
  type AgentRunStatus,
  type BackgroundAgent,
  type BackgroundAgentRun,
  type TerminalPreset,
} from "../api";
import { AgentIcon } from "../components/AgentIcon";
import { designAgentPrompt } from "../state/agentPrompts";
import {
  agentForm,
  changedSettings,
  folderOptions,
  runTime,
  type AgentForm,
  type FolderOption,
} from "../state/backgroundAgents";
import { useProjectHistory } from "./ProjectLayout";

const XtermPane = lazy(() => import("../components/XtermPane"));

const mainButton =
  "inline-flex items-center gap-1.5 rounded-md bg-neutral-900 px-2.5 py-1 text-xs font-medium text-white transition hover:bg-neutral-800 disabled:opacity-40 dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover";
const plainButton =
  "inline-flex items-center gap-1.5 rounded-md border border-neutral-200 px-2.5 py-1 text-xs text-neutral-600 transition hover:border-neutral-300 hover:text-neutral-950 disabled:opacity-40 dark:border-neutral-800 dark:text-neutral-300 dark:hover:border-neutral-700 dark:hover:text-neutral-50";
const deleteButton =
  "inline-flex items-center gap-1 rounded-md border border-neutral-200 px-2.5 py-1 text-xs text-neutral-500 transition hover:border-rose-300 hover:text-rose-600 disabled:opacity-40 dark:border-neutral-800 dark:text-neutral-400 dark:hover:border-rose-900 dark:hover:text-rose-400";
const inputClass =
  "w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 text-sm text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100";
const titleClass = "text-xl font-semibold tracking-tight text-neutral-950 dark:text-neutral-50";

/** Agents are saved by another process, so the page has to ask for changes. */
const REFRESH_MS = 2000;

const STATUS: Record<AgentRunStatus, { label: string; className: string }> = {
  running: { label: "Running", className: "bg-sky-50 text-sky-800 dark:bg-sky-950/40 dark:text-sky-300" },
  working: { label: "Working", className: "bg-sky-50 text-sky-800 dark:bg-sky-950/40 dark:text-sky-300" },
  needs_you: {
    label: "Needs you",
    className: "bg-amber-100 text-amber-900 dark:bg-amber-950/60 dark:text-amber-200",
  },
  done: {
    label: "Done",
    className: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300",
  },
  stopped: {
    label: "Stopped",
    className: "bg-neutral-100 text-neutral-600 dark:bg-neutral-800 dark:text-neutral-300",
  },
};

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));

/** The project's agents, kept up to date while the page is visible. */
function useAgents(slug: string) {
  const [agents, setAgents] = useState<BackgroundAgent[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Answers to changes are newer than a list that was asked for before them
  const changesRef = useRef(0);

  const show = useCallback((next: BackgroundAgent[]) => {
    changesRef.current += 1;
    setAgents(next);
  }, []);

  const load = useCallback(async () => {
    const changes = changesRef.current;
    try {
      const { agents: next } = await api.backgroundAgents(slug);
      if (changes === changesRef.current) {
        setAgents((current) => (JSON.stringify(current) === JSON.stringify(next) ? current : next));
      }
      setError(null);
    } catch (err) {
      setError(messageOf(err));
    }
  }, [slug]);

  useEffect(() => {
    void load();
    const refresh = () => {
      if (document.visibilityState === "visible") void load();
    };
    const timer = window.setInterval(refresh, REFRESH_MS);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [load]);

  return { agents, error, show };
}

function useAgentClis(): TerminalPreset[] {
  const [clis, setClis] = useState<TerminalPreset[]>([]);
  useEffect(() => {
    api
      .terminalPresets()
      .then(({ presets }) => setClis(presets.filter((preset) => !preset.is_shell)))
      .catch(() => {}); // the agent's own id is shown instead
  }, []);
  return clis;
}

const labelOf = (clis: TerminalPreset[], cli: string) => clis.find((preset) => preset.id === cli)?.label ?? cli;

const agentsHref = (slug: string) => `/projects/${encodeURIComponent(slug)}/agents`;

/** The list of a project's agents. */
export function AgentsView() {
  const { slug = "" } = useParams();
  // A new page for each project, so a slow answer never shows under another project
  return <AgentList key={slug} slug={slug} />;
}

function AgentList({ slug }: { slug: string }) {
  const { agents, error } = useAgents(slug);
  const clis = useAgentClis();
  const { askAgent } = useProjectHistory();

  if (!agents && !error) return <p className="text-sm text-neutral-400">Loading…</p>;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-neutral-200 pb-5 dark:border-neutral-800">
        <div className="min-w-0 flex-1">
          <h1 className={titleClass}>Autonomous agents</h1>
          <p className="mt-1 text-sm text-neutral-500">
            Work you hand to an agent again and again. Two come with Dusk, and you design your own in a chat.
          </p>
        </div>
        <button
          type="button"
          onClick={() => askAgent(designAgentPrompt(slug), "Inserted Design an agent prompt")}
          className={mainButton}
        >
          <Plus className="h-3.5 w-3.5" />
          New agent
        </button>
      </header>

      {error && <Problem>{error}</Problem>}

      {agents && (
        <ul className="grid gap-3 sm:grid-cols-2">
          {agents.map((agent) => (
            <li key={agent.id}>
              <Link
                to={`${agentsHref(slug)}/${agent.id}`}
                className="block h-full rounded-lg border border-neutral-200 px-4 py-3.5 transition hover:border-neutral-400 focus:outline-none focus-visible:ring-1 focus-visible:ring-[#ff9e64] dark:border-neutral-800 dark:hover:border-neutral-600"
              >
                <span className="flex items-center justify-between gap-3">
                  <span className="truncate text-sm font-medium text-neutral-950 dark:text-neutral-50">
                    {agent.name}
                  </span>
                  {agent.run && <StatusBadge status={agent.run.status} />}
                </span>
                {agent.description && (
                  <span className="mt-0.5 line-clamp-2 text-xs text-neutral-500">{agent.description}</span>
                )}
                <AgentPlace agent={agent} clis={clis} />
                {agent.run?.summary && (
                  <span className="mt-2 line-clamp-2 text-xs text-neutral-800 dark:text-neutral-200">
                    {agent.run.summary}
                  </span>
                )}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function StatusBadge({ status }: { status: AgentRunStatus }) {
  const { label, className } = STATUS[status];
  return <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${className}`}>{label}</span>;
}

/** Which CLI runs the agent, and in which folder. */
function AgentPlace({ agent, clis }: { agent: BackgroundAgent; clis: TerminalPreset[] }) {
  const label = labelOf(clis, agent.cli);
  return (
    <span className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-neutral-600 dark:text-neutral-400">
      <span className="inline-flex items-center gap-1.5">
        <AgentIcon preset={agent.cli} label={label} />
        {label}
      </span>
      <span className="font-mono" title={agent.folder}>
        {agent.folder_label}
      </span>
      {!agent.folder_exists && <span className="text-amber-700 dark:text-amber-300">Folder is missing</span>}
    </span>
  );
}

function Problem({ children }: { children: ReactNode }) {
  return (
    <div
      role="alert"
      className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm whitespace-pre-line text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300"
    >
      {children}
    </div>
  );
}

/** One agent. */
export function AgentView() {
  const { slug = "", agentId = "" } = useParams();
  return <AgentPage key={`${slug}/${agentId}`} slug={slug} agentId={Number(agentId)} />;
}

function AgentPage({ slug, agentId }: { slug: string; agentId: number }) {
  const { agents, error, show } = useAgents(slug);
  const clis = useAgentClis();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [action, setAction] = useState<"run" | "stop" | "resume" | null>(null);
  // Take the keyboard only for a terminal the user started here, not when the page is opened
  const [startedHere, setStartedHere] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const agent = agents?.find((other) => other.id === agentId);
  const run = agent?.run;

  const control = async (next: "run" | "stop" | "resume") => {
    setAction(next);
    setFailure(null);
    if (next !== "stop") setStartedHere(true);
    try {
      show((await api.controlBackgroundAgent(slug, agentId, next)).agents);
    } catch (err) {
      setFailure(messageOf(err));
    } finally {
      setAction(null);
    }
  };

  const remove = async () => {
    setBusy(true);
    setFailure(null);
    try {
      await api.deleteBackgroundAgent(slug, agentId);
      navigate(agentsHref(slug), { replace: true });
    } catch (err) {
      setFailure(messageOf(err));
      setBusy(false);
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-6">
      <Link
        to={agentsHref(slug)}
        className="inline-flex items-center gap-1 text-xs text-neutral-500 hover:text-neutral-900 dark:hover:text-neutral-100"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        Autonomous agents
      </Link>

      {(failure ?? error) && <Problem>{failure ?? error}</Problem>}
      {!agents && !error && <p className="text-sm text-neutral-400">Loading…</p>}
      {agents && !agent && <p className="text-sm text-neutral-500">This agent no longer exists.</p>}

      {agent && (
        <header className="border-b border-neutral-200 pb-5 dark:border-neutral-800">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0 flex-1">
              <h1 className={`${titleClass} break-words`}>{agent.name}</h1>
              {agent.description && <p className="mt-1 text-sm text-neutral-500">{agent.description}</p>}
              <AgentPlace agent={agent} clis={clis} />
            </div>
            {!editing && (
              <div className="flex shrink-0 items-center gap-2">
                {run?.running && (
                  <button
                    type="button"
                    disabled={action !== null}
                    onClick={() => void control("stop")}
                    className={run.status === "done" ? plainButton : mainButton}
                  >
                    <Square className="h-3.5 w-3.5" />
                    {action === "stop" ? "Stopping…" : "Stop"}
                  </button>
                )}
                {run?.resumable && (
                  <button
                    type="button"
                    disabled={busy || action !== null}
                    onClick={() => void control("resume")}
                    title="Continue the last conversation"
                    className={plainButton}
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    {action === "resume" ? "Resuming…" : "Resume"}
                  </button>
                )}
                {/* A finished agent can run again while its session is still open */}
                {(!run?.running || run.status === "done") && (
                  <button
                    type="button"
                    disabled={busy || action !== null}
                    onClick={() => void control("run")}
                    className={mainButton}
                  >
                    <Play className="h-3.5 w-3.5" />
                    {action === "run" ? "Starting…" : "Run"}
                  </button>
                )}
                <button type="button" disabled={busy} onClick={() => setEditing(true)} className={plainButton}>
                  <Pencil className="h-3.5 w-3.5" />
                  Edit
                </button>
                {!agent.predefined && (
                  <button
                    type="button"
                    disabled={busy || deleting || action !== null || run?.running}
                    title={run?.running ? "Stop it first" : undefined}
                    onClick={() => setDeleting(true)}
                    className={deleteButton}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Delete
                  </button>
                )}
              </div>
            )}
          </div>
          {deleting && !editing && !run?.running && (
            <div className="mt-4 flex flex-wrap items-center gap-2 text-xs">
              <p className="text-neutral-700 dark:text-neutral-300">
                Delete {agent.name}? Its instructions can't be recovered.
              </p>
              <button type="button" autoFocus onClick={() => setDeleting(false)} className={plainButton}>
                Keep
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void remove()}
                className="rounded-md bg-rose-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-rose-700 disabled:opacity-40"
              >
                {busy ? "Deleting…" : "Delete"}
              </button>
            </div>
          )}
        </header>
      )}

      {run && (
        <section>
          <div role="status" className="mb-2">
            <RunLine run={run} />
          </div>
          {run.terminal_id && (
            <RunTerminal
              key={run.terminal_id}
              slug={slug}
              terminalId={run.terminal_id}
              running={run.running}
              autoFocus={startedHere}
            />
          )}
        </section>
      )}

      {agent && !editing && (
        <section>
          <div className="mb-2 flex min-h-7 flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">Instructions</h2>
            {agent.edited && <ResetInstructions slug={slug} agent={agent} onReset={show} onFailure={setFailure} />}
          </div>
          <pre className="rounded-lg border border-neutral-200 bg-neutral-50/70 px-4 py-3 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap text-neutral-800 dark:border-neutral-800 dark:bg-neutral-900/50 dark:text-neutral-200">
            {agent.instructions}
          </pre>
        </section>
      )}

      {run && !editing && <PastRuns slug={slug} agentId={agentId} latest={run} />}

      {agent && editing && (
        <EditAgent
          slug={slug}
          agent={agent}
          clis={clis}
          onSaved={(next) => {
            show(next);
            setEditing(false);
          }}
          onClose={() => {
            setEditing(false);
            setDeleting(false);
          }}
        />
      )}
    </div>
  );
}

/** A run in one line: its status, when it was, and what the agent said about it. */
function RunLine({ run }: { run: BackgroundAgentRun }) {
  return (
    <span className="flex items-baseline gap-2.5 text-xs">
      <StatusBadge status={run.status} />
      <span className="shrink-0 text-neutral-500">{runTime(run)}</span>
      <span className="min-w-0 break-words text-neutral-800 dark:text-neutral-200">{run.summary}</span>
    </span>
  );
}

interface PastRunsProps {
  slug: string;
  agentId: number;
  latest: BackgroundAgentRun;
}

/** The runs before the last one. */
function PastRuns({ slug, agentId, latest }: PastRunsProps) {
  const [runs, setRuns] = useState<BackgroundAgentRun[]>([]);
  useEffect(() => {
    let active = true;
    api
      .backgroundAgentRuns(slug, agentId)
      .then((res) => {
        if (active) setRuns(res.runs);
      })
      .catch(() => {}); // the rest of the page still works
    return () => {
      active = false;
    };
  }, [slug, agentId, latest.id]);

  const past = runs.filter((run) => run.id !== latest.id);
  if (past.length === 0) return null;
  return (
    <section>
      <h2 className="mb-2 text-sm font-semibold text-neutral-900 dark:text-neutral-100">Past runs</h2>
      <ul className="divide-y divide-neutral-200 rounded-lg border border-neutral-200 dark:divide-neutral-800 dark:border-neutral-800">
        {past.map((run) => (
          <li key={run.id} className="px-4 py-2.5">
            <RunLine run={run} />
          </li>
        ))}
      </ul>
    </section>
  );
}

interface ResetInstructionsProps {
  slug: string;
  agent: BackgroundAgent;
  onReset: (agents: BackgroundAgent[]) => void;
  onFailure: (message: string | null) => void;
}

/** Goes back to the instructions that come with Dusk, after asking. */
function ResetInstructions({ slug, agent, onReset, onFailure }: ResetInstructionsProps) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);

  const reset = async () => {
    setBusy(true);
    onFailure(null);
    try {
      onReset((await api.resetBackgroundAgent(slug, agent.id, agent.version)).agents);
    } catch (err) {
      onFailure(messageOf(err));
      setBusy(false);
      setAsking(false);
    }
  };

  if (!asking) {
    return (
      <button type="button" onClick={() => setAsking(true)} className={plainButton}>
        <RotateCcw className="h-3.5 w-3.5" />
        Use Dusk's version
      </button>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <p className="text-neutral-700 dark:text-neutral-300">Replace your instructions? They can't be recovered.</p>
      <button type="button" autoFocus onClick={() => setAsking(false)} className={plainButton}>
        Keep mine
      </button>
      <button
        type="button"
        disabled={busy}
        onClick={() => void reset()}
        className="rounded-md bg-rose-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-rose-700 disabled:opacity-40"
      >
        {busy ? "Replacing…" : "Replace"}
      </button>
    </div>
  );
}

interface RunTerminalProps {
  slug: string;
  terminalId: string;
  running: boolean;
  autoFocus: boolean;
}

/** The terminal of a run, where the user answers the agent. */
function RunTerminal({ slug, terminalId, running, autoFocus }: RunTerminalProps) {
  const [connected, setConnected] = useState(true);
  const [attempt, setAttempt] = useState(0);
  return (
    <>
      <div className="h-[60vh] min-h-80 overflow-hidden rounded-lg border border-neutral-200 dark:border-neutral-800">
        <Suspense fallback={<p className="p-4 text-xs text-neutral-400">Loading terminal…</p>}>
          <XtermPane
            key={attempt}
            slug={slug}
            sessionId={terminalId}
            autoFocus={autoFocus && running}
            onConnectionChange={setConnected}
          />
        </Suspense>
      </div>
      {running && !connected && (
        <p role="alert" className="mt-2 flex items-center gap-2 text-xs text-amber-700 dark:text-amber-300">
          The connection to this terminal was lost.
          <button type="button" onClick={() => setAttempt((n) => n + 1)} className={plainButton}>
            Reconnect
          </button>
        </p>
      )}
    </>
  );
}

interface EditAgentProps {
  slug: string;
  /** The agent as it is now. It can change while the form is open. */
  agent: BackgroundAgent;
  clis: TerminalPreset[];
  onSaved: (agents: BackgroundAgent[]) => void;
  onClose: () => void;
}

function EditAgent({ slug, agent, clis, onSaved, onClose }: EditAgentProps) {
  // What the user started from. The form keeps their text when the agent changes meanwhile.
  const [base, setBase] = useState(agent);
  const [form, setForm] = useState<AgentForm>(() => agentForm(agent));
  const [folders, setFolders] = useState<FolderOption[]>([]);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const outdated = agent.version !== base.version;
  const changes = useMemo(() => changedSettings(agentForm(base), form), [base, form]);

  useEffect(() => {
    api
      .projectWorktrees(slug)
      .then(({ repos }) => setFolders(folderOptions(repos)))
      .catch(() => {}); // the folder can still be typed
  }, [slug]);

  const set = (change: Partial<AgentForm>) => setForm((current) => ({ ...current, ...change }));

  const loadNewer = () => {
    setBase(agent);
    setForm(agentForm(agent));
    setFailure(null);
  };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (Object.keys(changes).length === 0) return onClose();
    setBusy(true);
    setFailure(null);
    try {
      const { agents } = await api.updateBackgroundAgent(slug, agent.id, { version: base.version, ...changes });
      onSaved(agents);
    } catch (err) {
      // For a stale edit, the notice below appears with the next refresh
      setFailure(err instanceof ApiError && err.status === 409 ? null : messageOf(err));
      setBusy(false);
    }
  };

  return (
    <form onSubmit={(e) => void save(e)} className="space-y-4">
      {outdated && (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-900/50 dark:bg-amber-950/30 dark:text-amber-200"
        >
          <p className="min-w-0 flex-1">
            This agent changed while you were editing, so your changes can't be saved. Copy what you want to keep, then
            load the new version.
          </p>
          <button type="button" onClick={loadNewer} className={plainButton}>
            Load the new version
          </button>
        </div>
      )}
      {failure && <Problem>{failure}</Problem>}

      <Field label="Name">
        <input required value={form.name} onChange={(e) => set({ name: e.target.value })} className={inputClass} />
      </Field>
      <Field label="Description">
        <input
          value={form.description}
          onChange={(e) => set({ description: e.target.value })}
          className={inputClass}
        />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Agent CLI">
          <select value={form.cli} onChange={(e) => set({ cli: e.target.value })} className={inputClass}>
            {!clis.some((cli) => cli.id === form.cli) && <option value={form.cli}>{form.cli}</option>}
            {clis.map((cli) => (
              <option key={cli.id} value={cli.id}>
                {cli.label}
                {cli.available ? "" : " (not installed)"}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Folder">
          <input
            required
            list="agent-folders"
            value={form.folder}
            onChange={(e) => set({ folder: e.target.value })}
            className={`${inputClass} font-mono`}
          />
          <datalist id="agent-folders">
            {folders.map((folder) => (
              <option key={folder.value} value={folder.value}>
                {folder.label}
              </option>
            ))}
          </datalist>
        </Field>
      </div>
      <Field label="Instructions">
        <textarea
          required
          rows={18}
          value={form.instructions}
          onChange={(e) => set({ instructions: e.target.value })}
          className={`${inputClass} font-mono text-xs leading-relaxed`}
        />
      </Field>

      <div className="flex items-center gap-2">
        <button type="submit" disabled={busy || outdated} className={mainButton}>
          {busy ? "Saving…" : "Save"}
        </button>
        <button type="button" disabled={busy} onClick={onClose} className={plainButton}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block space-y-1.5">
      <span className="block text-xs font-medium text-neutral-700 dark:text-neutral-300">{label}</span>
      {children}
    </label>
  );
}
