import { RefreshCw, WifiOff } from "lucide-react";

/** Shown when Dusk stops answering, which on a phone is mostly a closed SSH tunnel. */
export function PhoneOffline({ onRetry }: { onRetry: () => void }) {
  return (
    <div
      role="alert"
      className="shrink-0 bg-amber-100 px-4 py-3 text-sm text-amber-900 dark:bg-amber-950/50 dark:text-amber-200"
    >
      <p className="flex items-center gap-2 text-[15px] font-semibold">
        <WifiOff className="h-4 w-4 shrink-0" />
        Can't reach Dusk
      </p>
      <p className="mt-1">Agents keep running. If you use an SSH tunnel, start it again.</p>
      <button
        type="button"
        onClick={onRetry}
        className="mt-2.5 inline-flex h-11 items-center gap-1.5 rounded-xl border border-amber-900/25 px-4 text-[15px] font-medium dark:border-amber-200/25"
      >
        <RefreshCw className="h-4 w-4" />
        Reconnect
      </button>
    </div>
  );
}
