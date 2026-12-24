import { useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { AlertTriangle, FileCog, Play, RefreshCw, Search, Server, Sparkles, Square } from "lucide-react";
import { api } from "../api";
import { TopBarActions, TopBarLocation } from "../components/shell/TopBar";
import { dispatchDuskCommand } from "../keybindings";
import { notStartedNotice, notStoppedNotice } from "../state/replaceExternal";
import { useRuntimeWorkspace } from "../state/runtimeWorkspace";

const barButton =
  "inline-flex h-7 items-center gap-1 rounded-md border border-neutral-200 bg-white px-2 text-xs font-medium text-neutral-700 transition hover:border-neutral-300 hover:text-neutral-950 disabled:opacity-50 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:border-neutral-700 dark:hover:text-neutral-50";

/** Runtime mode's main area: live logs for the service selected in the side panel. */
export function RuntimeView() {
  const { slug = "" } = useParams();
  const {
    status,
    selectedLog,
    logFilter,
    setLogFilter,
    busyKey,
    error,
    refresh,
    runAction,
    runReplacing,
    openFile,
  } = useRuntimeWorkspace();

  const [logLines, setLogLines] = useState<string[]>([]);
  const [logPath, setLogPath] = useState("");
  const [followLogs, setFollowLogs] = useState(true);
  const logBottomRef = useRef<HTMLDivElement | null>(null);

  // Live log stream for the selected service or infrastructure
  useEffect(() => {
    setLogLines([]);
    setLogPath("");
    if (!slug || !selectedLog) return;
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
    if (followLogs) logBottomRef.current?.scrollIntoView({ behavior: "auto" });
  }, [logLines, followLogs]);

  const filteredLines = useMemo(() => {
    const query = logFilter.trim().toLowerCase();
    return query ? logLines.filter((line) => line.toLowerCase().includes(query)) : logLines;
  }, [logLines, logFilter]);

  const down = async (includeInfra: boolean) => {
    const res = await api.runtimeDown(slug, includeInfra);
    return { status: res.status, notice: notStoppedNotice([...res.services, ...res.infra]) };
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

  const errorBanner = error && (
    <div className="border-b border-rose-200 bg-rose-50 px-4 py-2 text-xs whitespace-pre-line text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
      {error}
    </div>
  );

  if (!status) {
    return (
      errorBanner || (
        <div className="flex flex-1 items-center justify-center text-xs text-neutral-400">
          Loading runtime status…
        </div>
      )
    );
  }

  if (!status.configured) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
        <Server className="h-8 w-8 text-neutral-300 dark:text-neutral-700" />
        <h2 className="mt-3 text-sm font-semibold text-neutral-900 dark:text-neutral-100">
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
            className="inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-neutral-800 dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Ask Agent to Scaffold runtime.yaml
          </button>
          <button
            type="button"
            onClick={refresh}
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
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <TopBarLocation>
        <span className="text-xs text-neutral-300 dark:text-neutral-700">/</span>
        <span
          title={logPath || undefined}
          className="truncate font-mono text-xs text-neutral-700 dark:text-neutral-300"
        >
          {selectedLog ? `${selectedLog}.log` : "Logs"}
        </span>
      </TopBarLocation>

      <TopBarActions>
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2 h-3 w-3 -translate-y-1/2 text-neutral-400" />
          <input
            type="text"
            value={logFilter}
            onChange={(e) => setLogFilter(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") e.currentTarget.blur();
            }}
            placeholder="Filter logs…"
            aria-label="Filter logs"
            className="h-7 w-32 rounded-md border border-neutral-200 bg-white pr-2 pl-7 text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none xl:w-44 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-100 dark:placeholder:text-neutral-500"
          />
        </div>
        <label className="flex cursor-pointer items-center gap-1.5 text-xs text-neutral-600 select-none dark:text-neutral-400">
          <input
            type="checkbox"
            checked={followLogs}
            onChange={(e) => setFollowLogs(e.target.checked)}
            className="h-3 w-3 accent-neutral-900 dark:accent-neutral-200"
          />
          Follow
        </label>
        <button
          type="button"
          onClick={() => void openFile()}
          title="Edit _meta/runtime.yaml"
          className={barButton}
        >
          <FileCog className="h-3 w-3" />
          runtime.yaml
        </button>
        <button
          type="button"
          disabled={busyKey !== null}
          onClick={() =>
            void runReplacing({
              key: "up",
              command: "up",
              run: async (replace, declined) => {
                const res = await api.runtimeUp(slug, { replace });
                const notice = notStartedNotice([...res.infra, ...res.services], declined);
                return { status: res.status, notice };
              },
            })
          }
          title="Start infrastructure and all services"
          className={barButton}
        >
          <Play className="h-3 w-3" />
          {busyKey === "up" ? "Starting…" : "Up all"}
        </button>
        <button
          type="button"
          disabled={busyKey !== null}
          onClick={() => void runAction("down", () => down(false))}
          title="Stop all services"
          className={barButton}
        >
          <Square className="h-3 w-3" />
          {busyKey === "down" ? "Stopping…" : "Down"}
        </button>
        {status.infra.length > 0 && (
          <button
            type="button"
            disabled={busyKey !== null}
            onClick={() => void runAction("down-infra", () => down(true))}
            title="Stop all services and infrastructure"
            className={barButton}
          >
            {busyKey === "down-infra" ? "Stopping…" : "Down + infra"}
          </button>
        )}
      </TopBarActions>

      {errorBanner}
      {[
        ...status.errors.map((text) => ({ text, cls: "text-rose-700 dark:text-rose-300" })),
        ...status.warnings.map((text) => ({ text, cls: "text-amber-800 dark:text-amber-300" })),
      ].map(({ text, cls }) => (
        <div
          key={text}
          className={`flex items-start gap-2 border-b border-neutral-200 px-4 py-2 text-xs dark:border-neutral-800 ${cls}`}
        >
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>{text}</span>
        </div>
      ))}

      <div className="min-h-0 flex-1 overflow-y-auto bg-neutral-950 p-4 font-mono text-[12px] leading-relaxed">
        {filteredLines.length === 0 ? (
          <p className="text-xs text-neutral-500">
            {logLines.length === 0
              ? "No log output yet. Start the service with Up all or `dusk run up`."
              : "No lines match the current filter."}
          </p>
        ) : (
          <pre className="break-words whitespace-pre-wrap text-neutral-200">
            {filteredLines.join("\n")}
          </pre>
        )}
        <div ref={logBottomRef} />
      </div>
    </div>
  );
}
