import {
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent,
  type Ref,
  type SyntheticEvent,
} from "react";
import { ArrowUp, Plus } from "lucide-react";
import { api } from "../api";
import type { AgentProfile } from "../state/agentProfiles";
import { insertMention, mentionAt, rankFiles } from "../state/fileMentions";
import { appendToDraft, promptKeyAction, promptToSubmit } from "../state/promptRules";
import { FilePicker } from "./FilePicker";
import type { XtermHandle } from "./XtermPane";

const MAX_HEIGHT = 200;
const PHONE_MAX_HEIGHT = 120;

/** Last known files per terminal, shown while a newer list loads. */
const filesBySession = new Map<string, string[]>();

export type TerminalConnection = "connecting" | "open" | "lost";

export interface PromptBoxHandle {
  focus: () => void;
  hasFocus: () => boolean;
  /** Type "@" at the end, which opens the file picker. */
  startMention: () => void;
}

interface PromptBoxProps {
  ref?: Ref<PromptBoxHandle>;
  slug: string;
  sessionId: string;
  profile: AgentProfile;
  draft: string;
  onDraftChange: (update: (draft: string) => string) => void;
  terminal: () => XtermHandle | null;
  connection: TerminalConnection;
  onReconnect: () => void;
  /** Whether keys currently go to the agent's own input. */
  agentFocused: boolean;
  /** Take focus when shown. */
  autoFocus: boolean;
  onFocus: () => void;
  /** On a phone, the box has a Send button, and a button that calls this to add things. */
  onPhoneAdd?: () => void;
}

/**
 * Writes prompts in the browser, so typing never waits for the server. Keys that mean something
 * to the agent are passed on; see promptKeyAction for the rules.
 */
export function PromptBox({
  ref,
  slug,
  sessionId,
  profile,
  draft,
  onDraftChange,
  terminal,
  connection,
  onReconnect,
  agentFocused,
  autoFocus,
  onFocus,
  onPhoneAdd,
}: PromptBoxProps) {
  const phone = onPhoneAdd !== undefined;
  const connected = connection === "open";
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const [caret, setCaret] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [files, setFiles] = useState<string[] | null>(() => filesBySession.get(sessionId) ?? null);
  const [selected, setSelected] = useState(0);
  // The "@" position the user closed the picker on
  const [dismissedAt, setDismissedAt] = useState<number | null>(null);
  const pendingCaretRef = useRef<number | null>(null);

  useImperativeHandle(ref, () => ({
    focus: () => inputRef.current?.focus(),
    hasFocus: () => document.activeElement === inputRef.current,
    startMention: () => {
      const next = appendToDraft(draft, "@");
      pendingCaretRef.current = next.length;
      onDraftChange(() => next);
      inputRef.current?.focus();
    },
  }));

  useEffect(() => {
    if (autoFocus) inputRef.current?.focus();
    // Only when the box appears, so later focus changes are not undone
  }, []);

  useLayoutEffect(() => {
    const input = inputRef.current;
    if (!input) return;
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, phone ? PHONE_MAX_HEIGHT : MAX_HEIGHT)}px`;
    if (pendingCaretRef.current !== null) {
      input.setSelectionRange(pendingCaretRef.current, pendingCaretRef.current);
      setCaret(pendingCaretRef.current);
      pendingCaretRef.current = null;
    }
  }, [draft]);

  const mention = useMemo(() => mentionAt(draft, caret), [draft, caret]);
  const pickerOpen = mention !== null && mention.start !== dismissedAt && !agentFocused;
  const matches = useMemo(
    () => (pickerOpen && mention ? rankFiles(files ?? [], mention.query) : []),
    [pickerOpen, mention, files]
  );

  useEffect(() => {
    if (mention === null) setDismissedAt(null);
  }, [mention]);

  useEffect(() => setSelected(0), [mention?.query, mention?.start]);

  // Each time the picker opens, look for files created since
  useEffect(() => {
    if (!pickerOpen) return;
    let active = true;
    api
      .terminalFiles(slug, sessionId)
      .then((res) => {
        filesBySession.set(sessionId, res.files);
        if (active) setFiles(res.files);
      })
      .catch(() => {
        if (active) setFiles((prev) => prev ?? []);
      });
    return () => {
      active = false;
    };
  }, [pickerOpen, slug, sessionId]);

  const chooseFile = (path: string) => {
    if (!mention) return;
    const next = insertMention(draft, mention, path);
    pendingCaretRef.current = next.caret;
    onDraftChange(() => next.text);
  };

  const submit = async () => {
    const text = promptToSubmit(draft, profile.handoffChars);
    const handle = terminal();
    if (!handle || !connected) return;
    const sentDraft = draft;
    setNotice(null);
    onDraftChange(() => "");
    const result = await handle.submitPrompt(text);
    if (result === "sent") return;
    onDraftChange((current) => (current ? `${sentDraft}\n${current}` : sentDraft));
    setNotice(
      result === "unknown"
        ? "Connection lost while sending. Check the agent before sending again."
        : "Not sent. The agent is not accepting input."
    );
  };

  const handlePickerKey = (e: KeyboardEvent): boolean => {
    if (!pickerOpen || !mention || e.nativeEvent.isComposing) return false;
    if (e.key === "Escape") {
      setDismissedAt(mention.start);
      return true;
    }
    if (matches.length === 0) return false;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      const step = e.key === "ArrowDown" ? 1 : -1;
      setSelected((index) => (index + step + matches.length) % matches.length);
      return true;
    }
    if ((e.key === "Enter" && !e.shiftKey && !phone) || (e.key === "Tab" && !e.shiftKey)) {
      chooseFile(matches[Math.min(selected, matches.length - 1)]);
      return true;
    }
    return false;
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (handlePickerKey(e)) {
      e.preventDefault();
      return;
    }
    const handle = terminal();
    const action = promptKeyAction(
      {
        key: e.key,
        shiftKey: e.shiftKey,
        ctrlKey: e.ctrlKey,
        altKey: e.altKey,
        metaKey: e.metaKey,
        isComposing: e.nativeEvent.isComposing,
      },
      {
        text: draft,
        // A phone types the agent's commands in the box, because its keyboard belongs to the box
        handoffChars: phone ? "" : profile.handoffChars,
        enterSends: !phone,
        applicationCursorKeys: handle?.applicationCursorKeys() ?? false,
      }
    );
    if (action.type === "edit") return;
    e.preventDefault();
    if (action.type === "submit") void submit();
    else if (action.type === "send") handle?.sendKeys(action.data);
    else if (action.type === "handoff") handle?.sendText(action.data);
  };

  const picker = pickerOpen && (
    <FilePicker
      files={matches}
      selected={selected}
      loading={files === null}
      large={phone}
      onSelect={chooseFile}
    />
  );
  const inputProps = {
    ref: inputRef,
    value: draft,
    spellCheck: false,
    "aria-label": `Prompt for ${profile.name}`,
    onChange: (e: ChangeEvent<HTMLTextAreaElement>) => {
      const { value, selectionStart } = e.target;
      setCaret(selectionStart);
      setNotice(null);
      onDraftChange(() => value);
    },
    onSelect: (e: SyntheticEvent<HTMLTextAreaElement>) =>
      setCaret(e.currentTarget.selectionStart),
    onKeyDown: handleKeyDown,
    onFocus,
  };

  if (phone) {
    return (
      <div data-prompt-box className="relative shrink-0 bg-white px-2 pt-1.5 pb-2 dark:bg-neutral-950">
        {picker}
        {notice && (
          <p role="status" className="px-2 pb-1.5 text-[13px] text-amber-700 dark:text-amber-400">
            {notice}
          </p>
        )}
        <div className="flex items-end gap-1.5">
          <button
            type="button"
            onClick={onPhoneAdd}
            aria-label="Add a file or a ready-made prompt"
            className="flex h-11 w-10 shrink-0 items-center justify-center rounded-xl text-neutral-600 active:bg-neutral-100 dark:text-neutral-300 dark:active:bg-neutral-800"
          >
            <Plus className="h-5 w-5" />
          </button>
          <textarea
            {...inputProps}
            rows={1}
            placeholder={`Message ${profile.name}`}
            className="block min-h-11 min-w-0 flex-1 resize-none rounded-xl border border-neutral-300 bg-transparent px-3 py-2.5 text-base leading-[22px] text-neutral-900 focus:border-[#ff9e64] focus:outline-none dark:border-neutral-700 dark:text-neutral-100"
          />
          <button
            type="button"
            disabled={!connected || !draft.trim()}
            // Keep the on-screen keyboard open
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => void submit()}
            aria-label="Send"
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-neutral-900 text-white disabled:opacity-30 dark:bg-solid dark:text-neutral-950"
          >
            <ArrowUp className="h-5 w-5" />
          </button>
        </div>
      </div>
    );
  }

  const status = notice ?? (connection === "lost" ? "Connection lost." : null);

  return (
    <div
      data-prompt-box
      className={`relative shrink-0 border-t px-2.5 py-2 ${
        agentFocused
          ? "border-neutral-200 bg-neutral-50 dark:border-neutral-800 dark:bg-neutral-950"
          : "border-neutral-300 bg-white dark:border-neutral-700 dark:bg-neutral-900"
      }`}
    >
      {picker}
      <textarea
        {...inputProps}
        rows={2}
        placeholder={
          agentFocused ? `Typing in ${profile.name}. Alt+I to return here.` : `Message ${profile.name}`
        }
        className={`block w-full resize-none rounded-md border bg-transparent px-2 py-1.5 text-[13px] leading-5 text-neutral-900 focus:outline-none dark:text-neutral-100 ${
          agentFocused
            ? "border-dashed border-neutral-300 opacity-60 dark:border-neutral-700"
            : "border-neutral-300 focus:border-[#ff9e64] dark:border-neutral-700 dark:focus:border-[#ff9e64]"
        }`}
      />
      <div className="mt-1.5 flex items-center gap-1.5 text-[11px] text-neutral-400">
        {profile.quickKeys.map((quick) => (
          <button
            key={quick.label}
            type="button"
            disabled={!connected}
            title={quick.title}
            // Keep focus where it is
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => terminal()?.sendKeys(quick.data)}
            className="inline-flex h-5 min-w-5 items-center justify-center rounded border border-neutral-200 bg-white px-1.5 font-mono text-[11px] text-neutral-700 hover:border-neutral-300 hover:bg-neutral-100 disabled:opacity-40 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:border-neutral-700 dark:hover:bg-neutral-800"
          >
            {quick.label}
          </button>
        ))}
        {status && (
          <span role="status" className="min-w-0 text-amber-700 dark:text-amber-400">
            {status}
          </span>
        )}
        {connection === "lost" && (
          <button
            type="button"
            onClick={onReconnect}
            className="ml-auto shrink-0 font-medium text-neutral-700 underline hover:text-neutral-950 dark:text-neutral-200 dark:hover:text-white"
          >
            Reconnect
          </button>
        )}
        {!status && (
          <button
            type="button"
            title="Switch between this box and the agent's own input (Alt+I)"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => (agentFocused ? inputRef.current : terminal())?.focus()}
            className="ml-auto truncate hover:text-neutral-700 dark:hover:text-neutral-200"
          >
            {agentFocused ? `Typing in ${profile.name}` : "Typing here"} · Alt+I to switch
          </button>
        )}
      </div>
    </div>
  );
}
