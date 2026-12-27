import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useParams } from "react-router-dom";
import { ChevronRight, FileCog, Plug, Plus, RefreshCw, Trash2 } from "lucide-react";
import {
  api,
  ApiError,
  type EditableText,
  type McpServer,
  type McpServersData,
  type McpStatus,
  type NewMcpServer,
} from "../api";
import { ApproveServerDialog, ServerSettings } from "../components/ApproveServerDialog";
import { FileEditorDialog } from "../components/FileEditorDialog";
import { PhoneSheet } from "../components/phone/PhoneSheet";
import {
  phoneIconButton,
  touchButton,
  touchCheck,
  touchCheckbox,
  touchField,
} from "../components/phone/styles";
import { PhoneHeaderActions } from "../components/shell/TopBar";
import { explainStatus, exposedSecrets, parsePairs } from "../state/mcpServers";
import { usePhoneLayout } from "../state/phoneLayout";

const mainButton =
  `inline-flex items-center gap-1.5 rounded-md bg-neutral-900 px-2.5 py-1 text-xs font-medium text-white transition hover:bg-neutral-800 disabled:opacity-40 dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover ${touchButton}`;
const plainButton =
  `inline-flex items-center gap-1.5 rounded-md border border-neutral-200 px-2.5 py-1 text-xs text-neutral-600 transition hover:border-neutral-300 hover:text-neutral-950 disabled:opacity-40 dark:border-neutral-800 dark:text-neutral-300 dark:hover:border-neutral-700 dark:hover:text-neutral-50 ${touchButton}`;
const removeButton =
  `inline-flex items-center gap-1 rounded-md border border-neutral-200 px-2.5 py-1 text-xs text-neutral-500 transition hover:border-rose-300 hover:text-rose-600 disabled:opacity-40 dark:border-neutral-800 dark:text-neutral-400 dark:hover:border-rose-900 dark:hover:text-rose-400 ${touchButton}`;
const inputClass =
  `w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 ${touchField}`;
const labelClass = "block text-xs font-medium text-neutral-700 phone:text-sm dark:text-neutral-300";

const STATUS: Record<McpStatus, { label: string; className: string }> = {
  ready: {
    label: "Ready",
    className: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300",
  },
  "login needed": {
    label: "Login needed",
    className: "bg-amber-50 text-amber-800 dark:bg-amber-950/40 dark:text-amber-300",
  },
  "not approved": {
    label: "Not approved",
    className: "bg-neutral-100 text-neutral-600 dark:bg-neutral-800 dark:text-neutral-300",
  },
  changed: {
    label: "Changed",
    className: "bg-amber-50 text-amber-800 dark:bg-amber-950/40 dark:text-amber-300",
  },
  "missing secret": {
    label: "Missing secret",
    className: "bg-amber-50 text-amber-800 dark:bg-amber-950/40 dark:text-amber-300",
  },
  invalid: {
    label: "Invalid",
    className: "bg-rose-50 text-rose-700 dark:bg-rose-950/30 dark:text-rose-300",
  },
};

/** What the last action on a server led to. */
interface Outcome {
  text: string;
  failed: boolean;
  notes: string[];
  /** The server refused its saved login, so offer a new one. */
  login?: boolean;
}

type Action = "approve" | "check" | "login" | "logout" | "remove" | "secret";

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));

export function McpServersView() {
  const { slug = "" } = useParams();
  // A new page for each project, so a slow answer never shows under another project
  return <McpServersPage key={slug} slug={slug} />;
}

function McpServersPage({ slug }: { slug: string }) {
  const [data, setData] = useState<McpServersData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<Record<string, Action | undefined>>({});
  const [outcomes, setOutcomes] = useState<Record<string, Outcome | undefined>>({});
  const [reviewing, setReviewing] = useState<{ server: McpServer; notice?: string } | null>(null);
  const [editing, setEditing] = useState<EditableText | null>(null);
  const phone = usePhoneLayout();
  const [addSheetOpen, setAddSheetOpen] = useState(false);

  // Answers to changes are newer than a list that was asked for before them
  const changesRef = useRef(0);
  const show = useCallback((next: McpServersData) => {
    changesRef.current += 1;
    setData(next);
  }, []);

  const load = useCallback(async () => {
    const changes = changesRef.current;
    try {
      const next = await api.mcpServers(slug);
      if (changes === changesRef.current) setData(next);
      setError(null);
    } catch (err) {
      setError(messageOf(err));
    }
  }, [slug]);

  // Also when coming back to Dusk: a pull, an agent or the terminal may have changed the list
  useEffect(() => {
    void load();
    const onFocus = () => void load();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [load]);

  const setOutcome = (name: string, outcome?: Outcome) =>
    setOutcomes((current) => ({ ...current, [name]: outcome }));

  /** Runs one action on a server. `describe` says how it went, if that is worth saying. */
  const run = async <T extends McpServersData>(
    name: string,
    action: Action,
    request: () => Promise<T>,
    describe: (result: T) => string | null
  ) => {
    setBusy((current) => ({ ...current, [name]: action }));
    setOutcome(name);
    try {
      const result = await request();
      show(result);
      const text = describe(result);
      if (text) setOutcome(name, { text, failed: false, notes: result.notes });
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      setOutcome(name, { text: messageOf(err), failed: true, notes: [], login: status === 401 });
      await load();
      throw err;
    } finally {
      setBusy((current) => ({ ...current, [name]: undefined }));
    }
  };

  const works = (name: string) => (result: McpServersData) => {
    const count = result.servers.find((server) => server.name === name)?.tools.length ?? 0;
    return `It works and offers ${count} ${count === 1 ? "tool" : "tools"}.`;
  };
  const ignore = () => {}; // the row already shows the failure

  const approve = async (server: McpServer) => {
    setReviewing(null);
    const { name, fingerprint } = server;
    try {
      await run(
        name,
        "approve",
        () => api.approveMcpServer(slug, name, fingerprint),
        (result) => `${works(name)(result)} Agent sessions that are already open need a restart.`
      );
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 409)) return;
      // The settings are not the ones the user saw, so show the new ones
      const fresh = await api.mcpServers(slug).catch(() => null);
      const changed = fresh?.servers.find((other) => other.name === name);
      if (changed?.fingerprint && changed.fingerprint !== fingerprint) {
        setOutcome(name);
        setReviewing({ server: changed, notice: "The settings changed meanwhile. These are the new ones." });
      }
    }
  };

  const openFile = async () => {
    try {
      setEditing(await api.mcpManifestRead(slug));
      setError(null);
    } catch (err) {
      setError(messageOf(err));
    }
  };

  if (!data && !error) return <p className="text-sm text-neutral-400">Loading…</p>;

  const servers = data?.servers ?? [];
  const problem = error ?? data?.error;

  const addServer = (
    <AddServer
      onAdd={async (server) => {
        const result = await api.addMcpServer(slug, server);
        setOutcome(server.name);
        show(result);
        setAddSheetOpen(false);
      }}
    />
  );

  return (
    <div className="space-y-8 phone:space-y-6">
      <PhoneHeaderActions>
        <button
          type="button"
          onClick={() => setAddSheetOpen(true)}
          aria-label="Add a server"
          className={phoneIconButton}
        >
          <Plus className="h-5 w-5" />
        </button>
      </PhoneHeaderActions>
      <header className="border-b border-neutral-200 pb-5 phone:hidden dark:border-neutral-800">
        <h1 className="text-xl font-semibold tracking-tight text-neutral-950 dark:text-neutral-50">MCP servers</h1>
        <p className="mt-1 text-sm text-neutral-500">
          Tools for every agent that works in this project, such as an issue tracker or a database. Agents get
          them through the <code className="text-xs">dusk</code> server they already have. The list is shared in{" "}
          <code className="text-xs">_meta/mcp.yaml</code>; approvals, secrets and logins stay on this computer.
        </p>
      </header>

      {problem && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm whitespace-pre-line text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300"
        >
          {problem}
        </div>
      )}

      <section>
        <div className="mb-3 flex items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
            Servers <span className="ml-1 text-xs font-normal text-neutral-400">{servers.length}</span>
          </h2>
          <div className="flex gap-2">
            <button type="button" onClick={() => void load()} className={plainButton}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
            <button type="button" onClick={() => void openFile()} className={plainButton}>
              <FileCog className="h-3.5 w-3.5" />
              Edit mcp.yaml
            </button>
          </div>
        </div>

        {servers.length === 0 ? (
          !problem && (
            <div className="rounded-xl border border-dashed border-neutral-300 px-6 py-10 text-center text-sm text-neutral-500 dark:border-neutral-800 dark:text-neutral-400">
              This project has no MCP servers yet.{phone ? " Add one with +." : " Add one below."}
            </div>
          )
        ) : (
          <ul className="divide-y divide-neutral-200 rounded-xl border border-neutral-200 bg-white dark:divide-neutral-800 dark:border-neutral-800 dark:bg-neutral-900/50">
            {servers.map((server) => (
              <ServerRow
                key={server.name}
                server={server}
                busy={busy[server.name]}
                outcome={outcomes[server.name]}
                onReview={() => setReviewing({ server })}
                onCheck={() =>
                  run(server.name, "check", () => api.checkMcpServer(slug, server.name), works(server.name)).catch(ignore)
                }
                onLogin={() =>
                  run(server.name, "login", () => api.loginMcpServer(slug, server.name), () => "You are logged in.").catch(
                    ignore
                  )
                }
                onLogout={() =>
                  run(server.name, "logout", () => api.logoutMcpServer(slug, server.name), (result) =>
                    result.cancelled
                      ? "You are logged out. Approve it to use it again."
                      : "The login is deleted here, but the service did not confirm it. You can also remove Dusk in your account settings there."
                  ).catch(ignore)
                }
                onRemove={() =>
                  run(server.name, "remove", () => api.removeMcpServer(slug, server.name), () => null).catch(ignore)
                }
                onSecret={(name, value) =>
                  run(server.name, "secret", () => api.setMcpSecret(slug, name, value), () => `Saved ${name}.`)
                }
                onEdit={() => void openFile()}
              />
            ))}
          </ul>
        )}
      </section>

      {!phone && addServer}
      {phone && addSheetOpen && (
        <PhoneSheet label="Add a server" onClose={() => setAddSheetOpen(false)}>
          <div className="px-4">{addServer}</div>
        </PhoneSheet>
      )}

      {reviewing && (
        <ApproveServerDialog
          key={reviewing.server.fingerprint}
          server={reviewing.server}
          notice={reviewing.notice}
          onApprove={() => void approve(reviewing.server)}
          onCancel={() => setReviewing(null)}
        />
      )}
      {editing && (
        <FileEditorDialog
          file={editing}
          language="yaml"
          note="A server whose settings change needs a new approval."
          onSave={async (content, baseHash) => show(await api.mcpManifestWrite(slug, content, baseHash))}
          onReload={() => api.mcpManifestRead(slug)}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}

interface ServerRowProps {
  server: McpServer;
  busy?: Action;
  outcome?: Outcome;
  onReview: () => void;
  onCheck: () => void;
  onLogin: () => void;
  onLogout: () => void;
  onRemove: () => void;
  onSecret: (name: string, value: string) => Promise<void>;
  onEdit: () => void;
}

function ServerRow({
  server,
  busy,
  outcome,
  onReview,
  onCheck,
  onLogin,
  onLogout,
  onRemove,
  onSecret,
  onEdit,
}: ServerRowProps) {
  const [open, setOpen] = useState(false);
  const [removing, setRemoving] = useState(false);
  const { name, status, settings, secrets, tools } = server;
  const invalid = status === "invalid";
  const needsLogin = status === "login needed" || (status === "ready" && outcome?.login);
  const missing = secrets.filter((secret) => !secret.saved);
  const address = settings.url ?? [settings.command, ...(settings.args ?? [])].join(" ");

  let waiting = "";
  if (busy === "login" || (busy === "approve" && settings.url)) {
    waiting = "Connecting. If your browser opens, finish the login there. Dusk waits up to five minutes.";
  } else if (busy === "approve") {
    waiting = "Starting it and reading its tools. The first start can take a minute if it has to download.";
  }

  return (
    <li className="px-4 py-3.5 phone:px-3.5">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <button
          type="button"
          disabled={invalid}
          aria-expanded={open}
          onClick={() => setOpen((current) => !current)}
          className="flex min-w-0 flex-1 items-center gap-3 text-left phone:min-h-11 phone:basis-full"
        >
          <Plug className="h-4 w-4 shrink-0 text-neutral-400" />
          <span className="min-w-0">
            <span className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-sm font-medium text-neutral-950 dark:text-neutral-50">{name}</span>
              <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium phone:text-xs ${STATUS[status].className}`}>
                {STATUS[status].label}
              </span>
              {tools.length > 0 && (
                <span className="text-xs text-neutral-500">
                  {tools.length} {tools.length === 1 ? "tool" : "tools"}
                </span>
              )}
              {!invalid && (
                <ChevronRight
                  className={`h-3.5 w-3.5 text-neutral-400 transition-transform ${open ? "rotate-90" : ""}`}
                />
              )}
            </span>
            <span className="block truncate font-mono text-xs text-neutral-500">{address}</span>
          </span>
        </button>

        <div className="flex shrink-0 items-center gap-2 phone:w-full phone:flex-wrap phone:*:flex-1">
          {invalid && (
            <button type="button" onClick={onEdit} className={mainButton}>
              Edit mcp.yaml
            </button>
          )}
          {(status === "not approved" || status === "changed") && (
            <button type="button" disabled={Boolean(busy)} onClick={onReview} className={mainButton}>
              {busy === "approve" ? "Connecting…" : "Review"}
            </button>
          )}
          {needsLogin && (
            <button type="button" disabled={Boolean(busy)} onClick={onLogin} className={mainButton}>
              {busy === "login" ? "Waiting…" : "Log in"}
            </button>
          )}
          {status === "ready" && !needsLogin && (
            <button type="button" disabled={Boolean(busy)} onClick={onCheck} className={plainButton}>
              {busy === "check" ? "Checking…" : busy === "login" ? "Waiting…" : "Check"}
            </button>
          )}
          {server.logged_in && (
            <button type="button" disabled={Boolean(busy)} onClick={onLogout} className={plainButton}>
              {busy === "logout" ? "Logging out…" : "Log out"}
            </button>
          )}
          <button
            type="button"
            disabled={Boolean(busy) || removing}
            onClick={() => setRemoving(true)}
            aria-label={`Remove ${name}`}
            className={removeButton}
          >
            <Trash2 className="h-3.5 w-3.5" />
            {busy === "remove" ? "Removing…" : "Remove"}
          </button>
        </div>
      </div>

      <div className="ml-7 space-y-3 text-xs phone:ml-0 phone:text-sm [&>*]:mt-2.5">
        {explainStatus(server) && !busy && (
          <p className="text-neutral-600 dark:text-neutral-400">{explainStatus(server)}</p>
        )}
        {waiting && (
          <p role="status" className="text-neutral-600 dark:text-neutral-400">
            {waiting}
          </p>
        )}
        {removing && !busy && (
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-neutral-700 dark:text-neutral-300">
              Remove {name} from mcp.yaml? Its approval and login on this computer go too.
            </p>
            <button type="button" autoFocus onClick={() => setRemoving(false)} className={plainButton}>
              Keep
            </button>
            <button
              type="button"
              onClick={() => {
                setRemoving(false);
                onRemove();
              }}
              className={`rounded-md bg-rose-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-rose-700 ${touchButton}`}
            >
              Remove
            </button>
          </div>
        )}
        {outcome && (
          <div
            role={outcome.failed ? "alert" : "status"}
            className={
              outcome.failed
                ? "whitespace-pre-line text-rose-700 dark:text-rose-300"
                : "text-emerald-700 dark:text-emerald-400"
            }
          >
            <p>{outcome.text}</p>
            {outcome.notes.length > 0 && (
              <ul className="mt-1 list-disc pl-4 text-neutral-600 dark:text-neutral-400">
                {outcome.notes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
            )}
          </div>
        )}
        {/* After a failure too: a wrong value is a likely reason */}
        {(open || outcome?.failed ? secrets : missing).map((secret) => (
          <SecretField key={secret.name} {...secret} busy={Boolean(busy)} onSave={onSecret} />
        ))}
        {open && !invalid && (
          <>
            <ServerSettings settings={settings} />
            {tools.length > 0 && (
              <ul className="max-h-80 space-y-1.5 overflow-y-auto">
                {tools.map((tool) => (
                  <li key={tool.name}>
                    <span className="font-mono text-neutral-900 dark:text-neutral-100">{tool.name}</span>
                    <p className="line-clamp-2 text-neutral-500">{tool.description}</p>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    </li>
  );
}

interface SecretFieldProps {
  name: string;
  saved: boolean;
  busy: boolean;
  onSave: (name: string, value: string) => Promise<void>;
}

/** Saves a value. A saved one is never shown, only replaced. */
function SecretField({ name, saved, busy, onSave }: SecretFieldProps) {
  const [value, setValue] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await onSave(name, value);
      setValue("");
    } catch {
      // the row shows why, and the value stays for another try
    }
  };
  return (
    <form onSubmit={(e) => void submit(e)} className="flex flex-wrap items-end gap-2">
      <label className="w-72 max-w-full space-y-1 phone:w-auto phone:min-w-0 phone:flex-1">
        <span className="block font-mono text-neutral-700 dark:text-neutral-300">{name}</span>
        <input
          type="password"
          autoComplete="new-password"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={saved ? "Saved. Type a new value" : "Value, kept on this computer"}
          className={`${inputClass} !py-1`}
        />
      </label>
      <button type="submit" disabled={busy || !value.trim()} className={saved ? plainButton : mainButton}>
        {saved ? "Replace" : "Save"}
      </button>
    </form>
  );
}

function AddServer({ onAdd }: { onAdd: (server: NewMcpServer) => Promise<void> }) {
  const [kind, setKind] = useState<"url" | "command">("url");
  const [name, setName] = useState("");
  const [target, setTarget] = useState("");
  const [pairs, setPairs] = useState("");
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const separator = kind === "url" ? ":" : "=";
  const exposed = exposedSecrets(pairs, separator);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setAdding(true);
    setError(null);
    try {
      const values = parsePairs(pairs, separator);
      await onAdd({
        name: name.trim(),
        ...(kind === "url" ? { url: target.trim(), headers: values } : { command: target.trim(), env: values }),
      });
      setName("");
      setTarget("");
      setPairs("");
    } catch (err) {
      setError(messageOf(err));
    } finally {
      setAdding(false);
    }
  };

  return (
    <section>
      <h2 className="mb-3 text-sm font-semibold text-neutral-900 dark:text-neutral-100">Add a server</h2>
      <form
        onSubmit={(e) => void submit(e)}
        className="space-y-4 rounded-xl border border-neutral-200 bg-neutral-50/60 p-5 phone:border-0 phone:bg-transparent phone:p-0 dark:border-neutral-800 dark:bg-neutral-900/40"
      >
        <fieldset className="flex flex-wrap gap-4 text-xs text-neutral-700 phone:gap-0 dark:text-neutral-300">
          <legend className="sr-only">How Dusk reaches it</legend>
          {(["url", "command"] as const).map((option) => (
            <label
              key={option}
              className={`flex cursor-pointer items-center gap-2 select-none phone:w-full ${touchCheck}`}
            >
              <input
                type="radio"
                name="mcp-kind"
                checked={kind === option}
                onChange={() => {
                  setKind(option);
                  setTarget("");
                  setPairs("");
                }}
                className={`accent-neutral-900 dark:accent-neutral-200 ${touchCheckbox}`}
              />
              {option === "url" ? "Connect to an address" : "Run a command on this computer"}
            </label>
          ))}
        </fieldset>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-12">
          <label className={`${labelClass} sm:col-span-4`}>
            Name
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="linear"
              autoCapitalize="off"
              spellCheck={false}
              className={`${inputClass} mt-1.5`}
            />
          </label>
          <label className={`${labelClass} sm:col-span-8`}>
            {kind === "url" ? "Address" : "Command"}
            <input
              type="text"
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              placeholder={kind === "url" ? "https://mcp.linear.app/mcp" : "npx -y some-server"}
              autoCapitalize="off"
              spellCheck={false}
              className={`${inputClass} mt-1.5`}
            />
          </label>
        </div>

        <label className={labelClass}>
          {kind === "url" ? "Headers" : "Environment variables"}{" "}
          <span className="font-normal text-neutral-500">(optional, one per line)</span>
          <textarea
            value={pairs}
            onChange={(e) => setPairs(e.target.value)}
            rows={2}
            placeholder={kind === "url" ? "Authorization: Bearer ${API_TOKEN}" : "DATABASE_URL=${DATABASE_URL}"}
            autoCapitalize="off"
            spellCheck={false}
            className={`${inputClass} mt-1.5`}
          />
        </label>
        <p
          className={`text-xs phone:text-[13px] ${exposed.length ? "text-amber-800 dark:text-amber-300" : "text-neutral-500 dark:text-neutral-400"}`}
        >
          {exposed.length > 0 && `${exposed.join(" and ")} looks like a secret, and this file is shared through git. `}
          Write a secret as <code className="font-mono">{"${NAME}"}</code>. Dusk then asks for its value and keeps it
          on this computer.
        </p>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-neutral-500 dark:text-neutral-400">
            Nothing runs or connects until you approve it.
          </p>
          <button
            type="submit"
            disabled={adding || !name.trim() || !target.trim()}
            className={`${mainButton} phone:w-full`}
          >
            <Plus className="h-3.5 w-3.5" />
            {adding ? "Adding…" : "Add server"}
          </button>
        </div>
        {error && (
          <p role="alert" className="text-xs whitespace-pre-line text-rose-600 dark:text-rose-400">
            {error}
          </p>
        )}
      </form>
    </section>
  );
}
