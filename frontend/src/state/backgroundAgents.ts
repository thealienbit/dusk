import type { BackgroundAgent, BackgroundAgentEdit, BackgroundAgentRun, WorktreeInfo } from "../api";

/** The settings a user can edit, as the form holds them. */
export type AgentForm = Required<Omit<BackgroundAgentEdit, "version">>;

export function agentForm(agent: BackgroundAgent): AgentForm {
  const { name, description, instructions, cli, folder } = agent;
  return { name, description, instructions, cli, folder };
}

/** Only what the user changed, so that saving does not check a setting they left alone. */
export function changedSettings(before: AgentForm, after: AgentForm): Partial<AgentForm> {
  const keys = Object.keys(after) as (keyof AgentForm)[];
  return Object.fromEntries(keys.filter((key) => after[key] !== before[key]).map((key) => [key, after[key]]));
}

const timeOf = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

/** When a run started, or when it ended. */
export function runTime({ running, started_at, ended_at }: BackgroundAgentRun): string {
  // Without an end, Dusk was killed during the run
  return running || !ended_at ? `Started ${timeOf(started_at)}` : `Ended ${timeOf(ended_at)}`;
}

export interface FolderOption {
  value: string;
  label: string;
}

/** Folders to suggest: the vault, then each repository with its worktrees. */
export function folderOptions(repos: Record<string, WorktreeInfo[]>): FolderOption[] {
  const worktrees = Object.entries(repos).flatMap(([repo, folders]) =>
    folders.map(({ path, branch, name, is_main }) => ({
      value: path,
      label: is_main ? repo : `${repo}:${branch ?? name}`,
    }))
  );
  return [{ value: "vault", label: "The project's docs" }, ...worktrees];
}
