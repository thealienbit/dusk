import type { RuntimeExternalRow, RuntimeReplace, RuntimeStartRow, RuntimeStopRow } from "../api";

export type ReplaceCommand = "up" | "restart" | "switch";

/** A question for the user: which of these processes may Dusk stop? */
export interface ReplaceQuestion {
  command: ReplaceCommand;
  rows: RuntimeExternalRow[];
}

/**
 * The rows to ask about before a command runs. `up` can skip a service, so it asks about every
 * process Dusk may stop. A restart or switch is all or nothing: when one process can't be stopped
 * the server refuses the command and says why, so there is nothing to ask.
 */
export function rowsToAsk(command: ReplaceCommand, rows: RuntimeExternalRow[]): RuntimeExternalRow[] {
  if (command !== "up" && rows.some((row) => !row.stoppable)) return [];
  return rows.filter((row) => row.stoppable);
}

/** Exactly the processes the user was shown and agreed to stop, per service. */
export function agreedProcesses(rows: RuntimeExternalRow[], agreed: ReadonlySet<string>): RuntimeReplace {
  return Object.fromEntries(
    rows
      .filter((row) => agreed.has(row.service))
      .map((row) => [row.service, row.processes.map(({ pid, started }) => ({ pid, started }))])
  );
}

/**
 * Services and infra that a command could not start: blocked ones, except those the user just
 * chose to skip, ones that failed, and ones that need something that failed.
 */
export function notStartedNotice(
  results: RuntimeStartRow[],
  declined: ReadonlySet<string> = new Set()
): string | null {
  const lines = results.flatMap((row) => {
    if (row.action === "skipped_external" && !declined.has(row.name))
      return [`${row.name} was not started: ${row.reason}`];
    // Infra uses "skipped" for optional entries whose source is missing; those need no message
    if (row.action === "skipped" && row.reason?.startsWith("needs "))
      return [`${row.name} was not started: ${row.reason}`];
    if (row.action === "failed" || row.action === "failed_optional") {
      const reason = row.reason || "failed to start";
      return [reason.startsWith(`${row.name} `) ? reason : `${row.name} ${row.reason ? "failed: " : ""}${reason}`];
    }
    return [];
  });
  return lines.length > 0 ? lines.join("\n") : null;
}

/** Services and infra that `down` could not stop. */
export function notStoppedNotice(results: RuntimeStopRow[]): string | null {
  const lines = results
    .filter((row) => row.action === "stop_failed")
    .map((row) => [`${row.name} was not stopped`, ...(row.notes ?? [])].join(": "));
  return lines.length > 0 ? lines.join("\n") : null;
}

export function confirmLabel(command: ReplaceCommand, agreed: number): string {
  if (command === "up") return agreed > 0 ? "Stop and start" : "Start the others";
  return command === "restart" ? "Stop and restart" : "Stop and switch";
}
