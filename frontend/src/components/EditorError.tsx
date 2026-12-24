import { Link } from "react-router-dom";

/** Shown in the Code view when Neovim or VS Code does not start. */
export function EditorError({
  title,
  message,
  onRetry,
}: {
  title: string;
  message: string;
  onRetry: () => void;
}) {
  return (
    <div className="m-6 max-w-lg rounded-lg border border-rose-200 bg-rose-50 p-4 text-xs text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
      <p className="font-medium">{title}</p>
      <p className="mt-1 font-mono text-[11px] break-words whitespace-pre-wrap">{message}</p>
      <div className="mt-3 flex items-center gap-2">
        <button
          type="button"
          onClick={onRetry}
          className="rounded-md bg-neutral-900 px-2.5 py-1 text-xs font-medium text-white dark:bg-solid dark:text-neutral-950"
        >
          Retry
        </button>
        <Link
          to="/settings"
          className="rounded-md border border-neutral-300 bg-white px-2.5 py-1 text-xs font-medium text-neutral-700 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200"
        >
          Open Settings
        </Link>
      </div>
    </div>
  );
}
