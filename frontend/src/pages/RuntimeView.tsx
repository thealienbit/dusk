import { useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { AlertTriangle, Check, FileCog, Play, RefreshCw, Search, Square } from "lucide-react";
import { PhoneSearchField } from "../components/phone/PhoneSearchField";
import { phoneButton, phoneIconButton } from "../components/phone/styles";
import { RuntimeSetup } from "../components/RuntimeSetup";
import { PhoneHeaderActions, TopBarActions, TopBarLocation } from "../components/shell/TopBar";
import { usePhoneLayout } from "../state/phoneLayout";
import { useRuntimeActions } from "../state/runtimeActions";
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
    openFile,
  } = useRuntimeWorkspace();
  const actions = useRuntimeActions();
  const phone = usePhoneLayout();

  const [logLines, setLogLines] = useState<string[]>([]);
  const [logPath, setLogPath] = useState("");
  const [followLogs, setFollowLogs] = useState(true);
  const [reloads, setReloads] = useState(0);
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
  }, [slug, selectedLog, reloads]);

  useEffect(() => {
    if (followLogs) logBottomRef.current?.scrollIntoView({ behavior: "auto" });
  }, [logLines, followLogs]);

  const filteredLines = useMemo(() => {
    const query = logFilter.trim().toLowerCase();
    return query ? logLines.filter((line) => line.toLowerCase().includes(query)) : logLines;
  }, [logLines, logFilter]);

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

  if (!status.configured) return <RuntimeSetup />;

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

      {phone ? (
        <>
          <PhoneHeaderActions>
            <button
              type="button"
              onClick={() => setReloads((n) => n + 1)}
              aria-label="Load the log again"
              className={phoneIconButton}
            >
              <RefreshCw className="h-5 w-5" />
            </button>
          </PhoneHeaderActions>
          <div className="flex shrink-0 gap-2 border-b border-neutral-200 px-3 py-2 dark:border-neutral-800">
            <div className="min-w-0 flex-1">
              <PhoneSearchField
                value={logFilter}
                placeholder="Filter log"
                onChange={setLogFilter}
                onSubmit={() => (document.activeElement as HTMLElement | null)?.blur()}
              />
            </div>
            <button
              type="button"
              aria-pressed={followLogs}
              onClick={() => setFollowLogs((on) => !on)}
              className={`${phoneButton} px-3.5`}
            >
              {followLogs && <Check className="h-4 w-4" />}
              Follow
            </button>
          </div>
        </>
      ) : (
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
            onClick={actions.up}
            title="Start infrastructure and all services"
            className={barButton}
          >
            <Play className="h-3 w-3" />
            {busyKey === "up" ? "Starting…" : "Up all"}
          </button>
          <button
            type="button"
            disabled={busyKey !== null}
            onClick={() => actions.down(false)}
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
              onClick={() => actions.down(true)}
              title="Stop all services and infrastructure"
              className={barButton}
            >
              {busyKey === "down-infra" ? "Stopping…" : "Down + infra"}
            </button>
          )}
        </TopBarActions>
      )}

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

      <div className="min-h-0 flex-1 overflow-y-auto bg-neutral-950 p-4 font-mono text-[12px] leading-relaxed phone:p-3">
        {filteredLines.length === 0 ? (
          <p className="text-xs text-neutral-500">
            {logLines.length === 0
              ? "No log output yet. Start the service with Up all or `dusk run up`."
              : "No lines match the current filter."}
          </p>
        ) : (
          <pre className="break-words whitespace-pre-wrap text-neutral-200 phone:[overflow-wrap:anywhere]">
            {filteredLines.join("\n")}
          </pre>
        )}
        <div ref={logBottomRef} />
      </div>
    </div>
  );
}
