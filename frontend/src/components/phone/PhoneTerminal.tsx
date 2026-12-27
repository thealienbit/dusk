import {
  Suspense,
  lazy,
  useImperativeHandle,
  useRef,
  useState,
  type Ref,
} from "react";
import { flushSync } from "react-dom";
import { AtSign } from "lucide-react";
import type { AgentProfile } from "../../state/agentProfiles";
import { phoneTextPixels } from "../../state/phoneTextSize";
import { appendToDraft } from "../../state/promptRules";
import { agentQuickActions } from "../agentQuickActions";
import { PromptBox, type PromptBoxHandle, type TerminalConnection } from "../PromptBox";
import type { XtermHandle } from "../XtermPane";
import { PhoneKeyRow } from "./PhoneKeyRow";
import { PhoneOffline } from "./PhoneOffline";
import { PhoneSheet } from "./PhoneSheet";
import { phoneGroup, phoneLabel, phoneRow, phoneRowIcon } from "./styles";

const XtermPane = lazy(() => import("../XtermPane"));

export interface PhoneTerminalHandle {
  /** Opens the keyboard for the terminal itself. Phones only allow it while a tap is handled. */
  typeInTerminal: (beforeFocus?: () => void) => void;
}

interface PhoneTerminalProps {
  ref?: Ref<PhoneTerminalHandle>;
  slug: string;
  projectName: string;
  terminalId: string;
  /** Whether something is running in it. An ended terminal can still be read. */
  alive: boolean;
  /** Null for a terminal without a prompt box, such as a shell. */
  profile: AgentProfile | null;
  draft: string;
  onDraftChange: (update: (draft: string) => string) => void;
  error?: string | null;
  onReconnect?: () => void;
  onExit?: (exitCode: number | null) => void;
}

/** A terminal on a phone, with keys to answer with and the prompt box. */
export function PhoneTerminal({
  ref,
  slug,
  projectName,
  terminalId,
  alive,
  profile,
  draft,
  onDraftChange,
  error,
  onReconnect,
  onExit,
}: PhoneTerminalProps) {
  const terminalRef = useRef<XtermHandle | null>(null);
  const promptRef = useRef<PromptBoxHandle | null>(null);
  const [connection, setConnection] = useState<TerminalConnection>("connecting");
  const [reconnects, setReconnects] = useState(0);
  const [adding, setAdding] = useState(false);
  // An agent with a prompt box only opens the keyboard for its terminal when asked to
  const [typing, setTyping] = useState(false);
  const lost = alive && connection === "lost";

  useImperativeHandle(ref, () => ({
    typeInTerminal: (beforeFocus) => {
      flushSync(() => {
        setTyping(true);
        beforeFocus?.();
      });
      terminalRef.current?.focus();
    },
  }));

  const reconnect = () => {
    onReconnect?.();
    setConnection("connecting");
    setReconnects((n) => n + 1);
  };

  return (
    <>
      {lost && <PhoneOffline onRetry={reconnect} />}
      {error && !lost && (
        <p
          role="alert"
          className="shrink-0 bg-rose-50 px-4 py-2.5 text-sm text-rose-700 dark:bg-rose-950/30 dark:text-rose-300"
        >
          {error}
        </p>
      )}

      <div className={`min-h-0 flex-1 ${lost ? "opacity-50" : ""}`}>
        <Suspense fallback={null}>
          <XtermPane
            key={reconnects}
            slug={slug}
            sessionId={terminalId}
            autoFocus={false}
            softKeyboard={!profile || typing}
            textSize={phoneTextPixels()}
            onConnectionChange={(open) => setConnection(open ? "open" : "lost")}
            onExit={onExit}
            onReady={(handle) => {
              terminalRef.current = handle;
            }}
          />
        </Suspense>
      </div>

      {alive && (
        <PhoneKeyRow
          profile={profile}
          terminal={() => terminalRef.current}
          disabled={connection !== "open"}
        />
      )}
      {alive && profile && (
        <PromptBox
          ref={promptRef}
          slug={slug}
          sessionId={terminalId}
          profile={profile}
          draft={draft}
          onDraftChange={onDraftChange}
          terminal={() => terminalRef.current}
          connection={connection}
          onReconnect={reconnect}
          agentFocused={false}
          autoFocus={false}
          onFocus={() => setTyping(false)}
          onPhoneAdd={() => setAdding(true)}
        />
      )}

      {adding && (
        <PhoneSheet label="Add to the prompt" onClose={() => setAdding(false)}>
          <div className={phoneGroup}>
            <button
              type="button"
              onClick={() => {
                setAdding(false);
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
                  setAdding(false);
                  onDraftChange((current) => appendToDraft(current, prompt));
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
