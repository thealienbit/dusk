import { useEffect, useState } from "react";
import { api, type AgentRunStatus, type BackgroundAgentRun } from "../api";
import { runTime } from "../state/backgroundAgents";

const STATUS: Record<AgentRunStatus, { label: string; className: string }> = {
  running: { label: "Running", className: "bg-sky-50 text-sky-800 dark:bg-sky-950/40 dark:text-sky-300" },
  working: { label: "Working", className: "bg-sky-50 text-sky-800 dark:bg-sky-950/40 dark:text-sky-300" },
  needs_you: {
    label: "Needs you",
    className: "bg-amber-100 text-amber-900 dark:bg-amber-950/60 dark:text-amber-200",
  },
  done: {
    label: "Done",
    className: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300",
  },
  stopped: {
    label: "Stopped",
    className: "bg-neutral-100 text-neutral-600 dark:bg-neutral-800 dark:text-neutral-300",
  },
};

export function StatusBadge({ status }: { status: AgentRunStatus }) {
  const { label, className } = STATUS[status];
  return <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium phone:text-xs ${className}`}>{label}</span>;
}

/** A run in one line: its status, when it was, and what the agent said about it. */
export function RunLine({ run }: { run: BackgroundAgentRun }) {
  return (
    <span className="flex items-baseline gap-2.5 text-xs phone:flex-wrap phone:gap-y-1 phone:text-[13px]">
      <StatusBadge status={run.status} />
      <span className="shrink-0 text-neutral-500">{runTime(run)}</span>
      <span className="min-w-0 break-words text-neutral-800 phone:basis-full dark:text-neutral-200">{run.summary}</span>
    </span>
  );
}

interface PastRunsProps {
  slug: string;
  agentId: number;
  latest: BackgroundAgentRun;
}

/** The runs before the last one. */
export function PastRuns({ slug, agentId, latest }: PastRunsProps) {
  const [runs, setRuns] = useState<BackgroundAgentRun[]>([]);
  useEffect(() => {
    let active = true;
    api
      .backgroundAgentRuns(slug, agentId)
      .then((res) => {
        if (active) setRuns(res.runs);
      })
      .catch(() => {}); // the rest of the page still works
    return () => {
      active = false;
    };
  }, [slug, agentId, latest.id]);

  const past = runs.filter((run) => run.id !== latest.id);
  if (past.length === 0) return null;
  return (
    <section>
      <h2 className="mb-2 text-sm font-semibold text-neutral-900 dark:text-neutral-100">Past runs</h2>
      <ul className="divide-y divide-neutral-200 rounded-lg border border-neutral-200 dark:divide-neutral-800 dark:border-neutral-800">
        {past.map((run) => (
          <li key={run.id} className="px-4 py-2.5">
            <RunLine run={run} />
          </li>
        ))}
      </ul>
    </section>
  );
}
