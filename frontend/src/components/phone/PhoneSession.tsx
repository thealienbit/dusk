import { useRef, useState, type FormEvent } from "react";
import { Ellipsis, Keyboard, Pencil, RotateCw, X } from "lucide-react";
import type { TerminalSessionInfo } from "../../api";
import type { AgentSessions } from "../../state/agentSessions";
import { PhoneHeader } from "./PhoneHeader";
import { sessionTitle } from "./PhoneSessionList";
import { PhoneSheet } from "./PhoneSheet";
import { PhoneTerminal, type PhoneTerminalHandle } from "./PhoneTerminal";
import {
  phoneButton,
  phoneGroup,
  phoneIconButton,
  phoneInput,
  phoneMainButton,
  phoneRow,
  phoneRowIcon,
} from "./styles";

interface PhoneSessionProps {
  slug: string;
  projectName: string;
  agent: AgentSessions;
  session: TerminalSessionInfo;
  onBack: () => void;
  onRestart: () => void;
}

/** One agent session on a phone: the terminal, keys to answer with, and the prompt box. */
export function PhoneSession({
  slug,
  projectName,
  agent,
  session,
  onBack,
  onRestart,
}: PhoneSessionProps) {
  const terminalRef = useRef<PhoneTerminalHandle | null>(null);
  const [sheet, setSheet] = useState<"menu" | "rename" | null>(null);
  const [name, setName] = useState("");

  const rename = (e: FormEvent) => {
    e.preventDefault();
    setSheet(null);
    void agent.renameSession(session.id, name);
  };

  const ended = !session.alive && !session.dormant;

  return (
    <>
      <PhoneHeader
        title={sessionTitle(session)}
        subtitle={[session.name?.trim() && session.label, session.cwd_label]
          .filter(Boolean)
          .join(" · ")}
        onBack={onBack}
      >
        <button
          type="button"
          onClick={() => setSheet("menu")}
          aria-label="Session menu"
          className={phoneIconButton}
        >
          <Ellipsis className="h-5 w-5" />
        </button>
      </PhoneHeader>

      {session.dormant ? (
        <p
          role={agent.error ? "alert" : "status"}
          className="flex min-h-0 flex-1 items-center justify-center px-6 text-center text-sm text-neutral-500"
        >
          {agent.error ?? `Resuming ${sessionTitle(session)}…`}
        </p>
      ) : (
        <PhoneTerminal
          key={session.id}
          ref={terminalRef}
          slug={slug}
          projectName={projectName}
          terminalId={session.id}
          alive={session.alive}
          profile={agent.promptProfile}
          draft={agent.drafts[session.id] ?? ""}
          onDraftChange={(update) => agent.updateDraft(session.id, update)}
          error={agent.error}
          onReconnect={agent.reload} // Dusk may have restarted, which gives sessions new ids
          onExit={(code) => agent.handleExit(session.id, code)}
        />
      )}

      {ended && (
        <div className="flex shrink-0 items-center justify-between gap-3 border-t border-neutral-200 px-4 py-2.5 dark:border-neutral-800">
          <p className="text-[15px] text-neutral-600 dark:text-neutral-300">This session has ended.</p>
          <button type="button" onClick={onRestart} className={phoneButton}>
            <RotateCw className="h-4 w-4" />
            Restart
          </button>
        </div>
      )}

      {sheet === "menu" && (
        <PhoneSheet label="Session" onClose={() => setSheet(null)}>
          <div className={phoneGroup}>
            <button
              type="button"
              onClick={() => {
                setName(session.name || "");
                setSheet("rename");
              }}
              className={phoneRow}
            >
              <Pencil className={phoneRowIcon} />
              Rename
            </button>
            {session.alive && (
              <button
                type="button"
                onClick={() => terminalRef.current?.typeInTerminal(() => setSheet(null))}
                className={phoneRow}
              >
                <Keyboard className={phoneRowIcon} />
                Type in the terminal
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                setSheet(null);
                onBack();
                void agent.closeSession(session.id);
              }}
              className={`${phoneRow} text-rose-700 dark:text-rose-400`}
            >
              <X className="h-[18px] w-[18px] shrink-0" />
              Close session
            </button>
          </div>
        </PhoneSheet>
      )}

      {sheet === "rename" && (
        <PhoneSheet label="Rename session" onClose={() => setSheet(null)}>
          <form onSubmit={rename} className="space-y-3 px-3">
            <input
              autoFocus
              type="text"
              enterKeyHint="done"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={session.label}
              aria-label="Session name"
              className={phoneInput}
            />
            <button type="submit" className={`${phoneMainButton} h-12 w-full`}>
              Save name
            </button>
          </form>
        </PhoneSheet>
      )}
    </>
  );
}
