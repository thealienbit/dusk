import { useEffect, useRef, useState } from "react";
import { confirmLabel, type ReplaceQuestion } from "../state/replaceExternal";
import { touchButton, touchCheck, touchCheckbox } from "./phone/styles";

const VERB = { restart: "restart", switch: "switch worktree" } as const;

interface ReplaceExternalDialogProps {
  question: ReplaceQuestion;
  /** The services whose blocking process may be stopped, or null to cancel the whole command. */
  onAnswer: (agreed: Set<string> | null) => void;
}

/** Asks before Dusk stops a process it didn't start. The default is always to leave it alone. */
export function ReplaceExternalDialog({ question, onAnswer }: ReplaceExternalDialogProps) {
  const { command, rows } = question;
  const [agreed, setAgreed] = useState<Set<string>>(new Set());
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const cancelRef = useRef<HTMLButtonElement | null>(null);
  const single = rows.reduce((count, row) => count + row.processes.length, 0) === 1;

  // A modal <dialog> keeps focus inside and closes on Escape. It focuses its first control when it
  // opens, so move on to Cancel: a stray Enter or Space must never agree to anything.
  useEffect(() => {
    const dialog = dialogRef.current;
    dialog?.showModal();
    cancelRef.current?.focus();
    return () => dialog?.close();
  }, []);

  const toggle = (service: string) =>
    setAgreed((current) => {
      const next = new Set(current);
      if (!next.delete(service)) next.add(service);
      return next;
    });

  // `up` can leave some processes alone; a restart or switch needs all of them out of the way
  const choosable = command === "up";
  const confirm = () => onAnswer(choosable ? agreed : new Set(rows.map((row) => row.service)));

  const subtitle =
    command === "up"
      ? "Tick what Dusk may stop. Services you leave unticked are skipped."
      : `Dusk has to stop ${single ? "it" : "them"} to ${VERB[command]}.`;

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="replace-external-title"
      onCancel={(e) => {
        e.preventDefault();
        onAnswer(null);
      }}
      onKeyDown={(e) => e.stopPropagation()} // keep Dusk's single-key shortcuts from firing behind it
      className="m-auto w-full max-w-xl rounded-xl border border-neutral-200 bg-white p-0 text-neutral-900 shadow-2xl backdrop:bg-black/55 dark:border-neutral-800 dark:bg-neutral-950 dark:text-neutral-100"
    >
      <div className="border-b border-neutral-200 px-4 py-3 dark:border-neutral-800">
        <h3 id="replace-external-title" className="text-sm font-semibold phone:text-base">
          Dusk didn't start {single ? "this process" : "these processes"}
        </h3>
        <p className="mt-0.5 text-xs text-neutral-500 phone:text-sm dark:text-neutral-400">
          {subtitle}
        </p>
      </div>

      <ul className="max-h-[50vh] space-y-3 overflow-y-auto px-4 py-3">
        {rows.map((row) => (
          <li key={row.service}>
            <p className="text-xs phone:text-sm">
              {row.port ? (
                <>
                  Port <span className="font-mono">{row.port}</span> is needed by{" "}
                  <strong>{row.service}</strong>, but it is used by:
                </>
              ) : (
                <>
                  <strong>{row.service}</strong> is already running outside Dusk:
                </>
              )}
            </p>
            <ul className="mt-1.5 space-y-1 rounded-md bg-neutral-100 px-2.5 py-2 font-mono text-[11px] dark:bg-neutral-900">
              {row.processes.map((proc) => (
                <li key={proc.pid} className="break-all">
                  <span className="text-neutral-500">pid {proc.pid}</span> {proc.command}
                </li>
              ))}
            </ul>
            {choosable && (
              <label className={`mt-1.5 flex w-fit cursor-pointer items-center gap-2 text-xs select-none ${touchCheck}`}>
                <input
                  type="checkbox"
                  checked={agreed.has(row.service)}
                  onChange={() => toggle(row.service)}
                  className={`h-3.5 w-3.5 accent-rose-600 ${touchCheckbox}`}
                />
                Stop {row.processes.length === 1 ? "it" : "them"} and start {row.service}
              </label>
            )}
          </li>
        ))}
      </ul>

      <div className="flex justify-end gap-2 border-t border-neutral-200 px-4 py-2.5 dark:border-neutral-800">
        <button
          type="button"
          ref={cancelRef}
          onClick={() => onAnswer(null)}
          className={`rounded-md border border-neutral-200 px-3 py-1.5 text-xs text-neutral-600 hover:bg-neutral-100 dark:border-neutral-800 dark:text-neutral-300 dark:hover:bg-neutral-800 ${touchButton}`}
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={confirm}
          className={`rounded-md px-3.5 py-1.5 text-xs font-medium ${touchButton} ${
            agreed.size > 0 || !choosable
              ? "bg-rose-600 text-white hover:bg-rose-700"
              : "bg-neutral-900 text-white hover:bg-neutral-800 dark:bg-solid dark:text-neutral-950"
          }`}
        >
          {confirmLabel(command, agreed.size)}
        </button>
      </div>
    </dialog>
  );
}
