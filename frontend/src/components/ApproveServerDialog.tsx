import { useEffect, useRef } from "react";
import type { McpServer } from "../api";
import { showExactly } from "../state/mcpServers";
import { touchButton } from "./phone/styles";

interface ApproveServerDialogProps {
  server: McpServer;
  /** Why the user is asked again, if they already were. */
  notice?: string;
  onApprove: () => void;
  onCancel: () => void;
}

/** The settings of a server, one `name: value` a row. */
export function ServerSettings({ settings }: { settings: McpServer["settings"] }) {
  const rows = Object.entries(settings).flatMap(([name, value]): [string, string][] => {
    if (typeof value === "string") return [[name, showExactly(value)]];
    if (Array.isArray(value)) return [[name, value.map(showExactly).join(" ")]];
    return Object.entries(value).map(([key, text]) => [`${name} ${showExactly(key)}`, showExactly(text)]);
  });
  return (
    <dl className="space-y-1 rounded-md bg-neutral-100 px-2.5 py-2 font-mono text-[11px] phone:text-[13px] dark:bg-neutral-900">
      {rows.map(([name, value]) => (
        <div key={name} className="flex gap-3">
          <dt className="w-32 shrink-0 break-all text-neutral-500 phone:w-24">{name}</dt>
          <dd className="min-w-0 break-all">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Shows exactly what will run or be connected to before the user allows it. */
export function ApproveServerDialog({ server, notice, onApprove, onCancel }: ApproveServerDialogProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const cancelRef = useRef<HTMLButtonElement | null>(null);

  // Start on Cancel: a stray Enter or Space must never approve anything
  useEffect(() => {
    const dialog = dialogRef.current;
    dialog?.showModal();
    cancelRef.current?.focus();
    return () => dialog?.close();
  }, []);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="approve-server-title"
      onCancel={(e) => {
        e.preventDefault();
        onCancel();
      }}
      onKeyDown={(e) => e.stopPropagation()} // keep Dusk's single-key shortcuts from firing behind it
      className="m-auto w-full max-w-xl rounded-xl border border-neutral-200 bg-white p-0 text-neutral-900 shadow-2xl backdrop:bg-black/55 dark:border-neutral-800 dark:bg-neutral-950 dark:text-neutral-100"
    >
      <div className="border-b border-neutral-200 px-4 py-3 dark:border-neutral-800">
        <h3 id="approve-server-title" className="text-sm font-semibold phone:text-base">
          Approve {server.name}?
        </h3>
        <p className="mt-0.5 text-xs text-neutral-500 phone:text-sm dark:text-neutral-400">
          {server.settings.command
            ? "This runs the command below on your computer, now and whenever an agent uses its tools."
            : "This connects to the address below, now and whenever an agent uses its tools."}
        </p>
      </div>
      <div className="max-h-[50vh] space-y-3 overflow-y-auto px-4 py-3">
        {notice && (
          <p role="alert" className="text-xs text-amber-800 dark:text-amber-300">
            {notice}
          </p>
        )}
        <ServerSettings settings={server.settings} />
        <p className="text-xs text-neutral-500 phone:text-sm dark:text-neutral-400">
          Agents in this project get every tool it offers, except those listed under{" "}
          <code className="font-mono">hide</code>.
          {!server.settings.command && " If it asks for a login, your browser opens."}
        </p>
      </div>
      <div className="flex justify-end gap-2 border-t border-neutral-200 px-4 py-2.5 dark:border-neutral-800">
        <button
          type="button"
          ref={cancelRef}
          onClick={onCancel}
          className={`rounded-md border border-neutral-200 px-3 py-1.5 text-xs text-neutral-600 hover:bg-neutral-100 dark:border-neutral-800 dark:text-neutral-300 dark:hover:bg-neutral-800 ${touchButton}`}
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={onApprove}
          className={`rounded-md bg-neutral-900 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-neutral-800 dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover ${touchButton}`}
        >
          Approve
        </button>
      </div>
    </dialog>
  );
}
