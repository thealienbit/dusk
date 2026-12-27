import { Suspense, lazy, useEffect, useRef, useState, type FormEvent } from "react";
import { flushSync } from "react-dom";
import { AtSign, Ellipsis, Keyboard, Pencil, RotateCw, X } from "lucide-react";
import type { TerminalSessionInfo } from "../../api";
import type { AgentSessions } from "../../state/agentSessions";
import { appendToDraft } from "../../state/promptRules";
import { agentQuickActions } from "../agentQuickActions";
import { PromptBox, type PromptBoxHandle, type TerminalConnection } from "../PromptBox";
import type { XtermHandle } from "../XtermPane";
import { PhoneHeader } from "./PhoneHeader";
import { PhoneKeyRow } from "./PhoneKeyRow";
import { PhoneOffline } from "./PhoneOffline";
import { sessionTitle } from "./PhoneSessionList";
import { PhoneSheet } from "./PhoneSheet";
import {
  phoneButton,
  phoneGroup,
  phoneIconButton,
  phoneInput,
  phoneLabel,
  phoneMainButton,
  phoneRow,
  phoneRowIcon,
} from "./styles";

const XtermPane = lazy(() => import("../XtermPane"));

/** Keeps about 50 characters on a line of a phone held upright. */
const MAX_FONT_SIZE = 12;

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
  const { promptProfile, updateDraft } = agent;
  const terminalRef = useRef<XtermHandle | null>(null);
  const promptRef = useRef<PromptBoxHandle | null>(null);
  const [connection, setConnection] = useState<TerminalConnection>("connecting");
  const [reconnects, setReconnects] = useState(0);
  const [sheet, setSheet] = useState<"menu" | "rename" | "add" | null>(null);
  const [name, setName] = useState("");
  // An agent with a prompt box only opens the keyboard for its terminal when asked to
  const [typing, setTyping] = useState(false);
  const typesInTerminal = !promptProfile || typing;

  useEffect(() => setConnection("connecting"), [session.id, reconnects]);

  const reconnect = () => {
    agent.reload(); // Dusk itself may have restarted, which gives sessions new ids
    setReconnects((n) => n + 1);
  };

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

      {session.alive && connection === "lost" && <PhoneOffline onRetry={reconnect} />}
      {agent.error && connection !== "lost" && (
        <p role="alert" className="shrink-0 bg-rose-50 px-4 py-2.5 text-sm text-rose-700 dark:bg-rose-950/30 dark:text-rose-300">
          {agent.error}
        </p>
      )}

      <div className={`min-h-0 flex-1 ${connection === "lost" && session.alive ? "opacity-50" : ""}`}>
        {session.dormant ? (
          <p className="flex h-full items-center justify-center text-sm text-neutral-500">
            Resuming {sessionTitle(session)}…
          </p>
        ) : (
          <Suspense fallback={null}>
            <XtermPane
              key={`${session.id}:${reconnects}`}
              slug={slug}
              sessionId={session.id}
              autoFocus={false}
              softKeyboard={typesInTerminal}
              maxFontSize={MAX_FONT_SIZE}
              onConnectionChange={(open) => setConnection(open ? "open" : "lost")}
              onExit={(code) => agent.handleExit(session.id, code)}
              onReady={(handle) => {
                terminalRef.current = handle;
              }}
            />
          </Suspense>
        )}
      </div>

      {ended && (
        <div className="flex shrink-0 items-center justify-between gap-3 border-t border-neutral-200 px-4 py-2.5 dark:border-neutral-800">
          <p className="text-[15px] text-neutral-600 dark:text-neutral-300">This session has ended.</p>
          <button
            type="button"
            onClick={onRestart}
            className={phoneButton}
          >
            <RotateCw className="h-4 w-4" />
            Restart
          </button>
        </div>
      )}

      {session.alive && (
        <PhoneKeyRow
          profile={promptProfile}
          terminal={() => terminalRef.current}
          disabled={connection !== "open"}
        />
      )}
      {session.alive && promptProfile && (
        <PromptBox
          key={session.id}
          ref={promptRef}
          slug={slug}
          sessionId={session.id}
          profile={promptProfile}
          draft={agent.drafts[session.id] ?? ""}
          onDraftChange={(update) => updateDraft(session.id, update)}
          terminal={() => terminalRef.current}
          connection={connection}
          onReconnect={reconnect}
          agentFocused={false}
          autoFocus={false}
          onFocus={() => setTyping(false)}
          onPhoneAdd={() => setSheet("add")}
        />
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
                onClick={() => {
                  // Phones only open the keyboard while the tap is being handled
                  flushSync(() => {
                    setTyping(true);
                    setSheet(null);
                  });
                  terminalRef.current?.focus();
                }}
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

      {sheet === "add" && (
        <PhoneSheet label="Add to the prompt" onClose={() => setSheet(null)}>
          <div className={phoneGroup}>
            <button
              type="button"
              onClick={() => {
                setSheet(null);
                promptRef.current?.startMention();
              }}
              className={phoneRow}
            >
              <AtSign className={phoneRowIcon} />
              Mention a file
            </button>
          </div>
          <h2 className={phoneLabel}>Ready-made prompts</h2>
          <div className={phoneGroup}>
            {agentQuickActions(slug, projectName).map(({ id, label, icon: Icon, prompt }) => (
              <button
                key={id}
                type="button"
                onClick={() => {
                  setSheet(null);
                  updateDraft(session.id, (draft) => appendToDraft(draft, prompt));
                }}
                className={phoneRow}
              >
                <Icon className={phoneRowIcon} />
                {label}
              </button>
            ))}
          </div>
        </PhoneSheet>
      )}
    </>
  );
}
