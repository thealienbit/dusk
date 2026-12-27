import { useState } from "react";
import { ChevronRight, Plus } from "lucide-react";
import type { TerminalSessionInfo } from "../../api";
import { formatRelativeTime, type AgentSessions } from "../../state/agentSessions";
import { AgentIcon } from "../AgentIcon";
import { PhoneHeader } from "./PhoneHeader";
import { PhoneOffline } from "./PhoneOffline";
import { phoneButton, phoneGroup, phoneHint, phoneLabel, phoneMainButton, phoneRow } from "./styles";

/** How many previous sessions show before "Show more". */
const HISTORY_STEP = 10;

export function sessionTitle(session: TerminalSessionInfo): string {
  return session.name?.trim() || session.label;
}

function sessionState(session: TerminalSessionInfo): string | null {
  if (session.dormant) return "Not running";
  return session.alive ? null : "Ended";
}

interface PhoneSessionListProps {
  projectName: string;
  agent: AgentSessions;
  onNew: () => void;
  onOpen: () => void;
}

/** The Agent tab: open sessions, and previous ones that can be continued. */
export function PhoneSessionList({ projectName, agent, onNew, onOpen }: PhoneSessionListProps) {
  const { sessions, sessionsLoaded, savedSessions, launching, error } = agent;
  const [shown, setShown] = useState(HISTORY_STEP);
  const [removing, setRemoving] = useState(false);
  const previous = savedSessions.filter(
    (record) => !record.active_terminal_id && !sessions.some((s) => s.record_id === record.id)
  );

  return (
    <>
      <PhoneHeader title="Agent" subtitle={projectName}>
        <button type="button" onClick={onNew} className={phoneMainButton}>
          <Plus className="h-4 w-4" />
          New
        </button>
      </PhoneHeader>
      {error && !sessionsLoaded && <PhoneOffline onRetry={agent.reload} />}
      {error && sessionsLoaded && (
        <p role="alert" className="shrink-0 bg-rose-50 px-4 py-2.5 text-sm text-rose-700 dark:bg-rose-950/30 dark:text-rose-300">
          {error}
        </p>
      )}
      <div className="min-h-0 flex-1 overflow-y-auto bg-neutral-50 pb-6 dark:bg-neutral-950">
        {!sessionsLoaded && !error && (
          <p className="px-4 pt-5 text-sm text-neutral-500">Loading sessions…</p>
        )}
        {sessionsLoaded && sessions.length === 0 && (
          <div className="px-8 pt-12 pb-4 text-center">
            <h2 className="text-base font-semibold">No open sessions</h2>
            <p className="mt-1.5 text-sm leading-relaxed text-neutral-500 dark:text-neutral-400">
              Start an agent to work on {projectName}. It keeps running when you close this page.
            </p>
            <button type="button" onClick={onNew} className={`${phoneMainButton} mt-5`}>
              <Plus className="h-4 w-4" />
              New session
            </button>
          </div>
        )}

        {sessions.length > 0 && (
          <>
            <h2 className={phoneLabel}>Open sessions</h2>
            <div className={phoneGroup}>
              {sessions.map((session) => {
                const state = sessionState(session);
                return (
                  <button
                    key={session.id}
                    type="button"
                    onClick={() => {
                      agent.setActiveId(session.id);
                      onOpen();
                    }}
                    className={phoneRow}
                  >
                    <span className="relative shrink-0">
                      <AgentIcon
                        preset={session.preset}
                        label={session.label}
                        className="h-[18px] w-[18px]"
                      />
                      <span
                        className={`absolute -right-1 -bottom-0.5 h-2 w-2 rounded-full ring-2 ring-white dark:ring-neutral-900 ${
                          session.alive ? "bg-emerald-500" : "bg-neutral-400 dark:bg-neutral-600"
                        }`}
                      />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate">{sessionTitle(session)}</span>
                      <span className={`block ${phoneHint}`}>
                        {[state, session.name?.trim() && session.label, session.cwd_label]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </span>
                    <ChevronRight className="h-4 w-4 shrink-0 text-neutral-400" />
                  </button>
                );
              })}
            </div>
          </>
        )}

        {previous.length > 0 && (
          <>
            <div className="flex items-end justify-between">
              <h2 className={phoneLabel}>Previous sessions</h2>
              <button
                type="button"
                onClick={() => setRemoving((r) => !r)}
                className="flex h-11 items-end px-4 pb-1.5 text-[13px] font-medium text-neutral-700 dark:text-neutral-300"
              >
                {removing ? "Done" : "Edit"}
              </button>
            </div>
            <div className={phoneGroup}>
              {previous.slice(0, shown).map((record) => (
                <div key={record.id} className={`${phoneRow} active:bg-transparent`}>
                  <AgentIcon
                    preset={record.preset}
                    label={record.preset_label}
                    className="h-[18px] w-[18px] shrink-0"
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate">{record.name || record.preset_label}</span>
                    <span className={`block ${phoneHint}`}>
                      {[formatRelativeTime(record.last_used_at), record.cwd_label]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </span>
                  {removing ? (
                    <button
                      type="button"
                      onClick={() => void agent.deleteSavedSession(record.id)}
                      aria-label={`Remove ${record.name || record.preset_label}`}
                      className={`${phoneButton} px-3 text-rose-700 dark:text-rose-400`}
                    >
                      Remove
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={launching}
                      onClick={async () => {
                        if (await agent.resumeSavedSession(record)) onOpen();
                      }}
                      aria-label={`Resume ${record.name || record.preset_label}`}
                      className={`${phoneButton} px-3`}
                    >
                      Resume
                    </button>
                  )}
                </div>
              ))}
            </div>
            {previous.length > shown && (
              <button
                type="button"
                onClick={() => setShown((n) => n + HISTORY_STEP)}
                className="mx-auto mt-2 block h-11 px-4 text-[15px] text-neutral-600 dark:text-neutral-300"
              >
                Show more ({previous.length - shown})
              </button>
            )}
          </>
        )}
      </div>
    </>
  );
}
