import type { ReactNode } from "react";
import { Check, ChevronDown, FolderGit2, GitBranch, Play } from "lucide-react";
import { NEW_WORKTREE, formatWorktreeOption, type AgentSessions } from "../../state/agentSessions";
import { AgentIcon } from "../AgentIcon";
import { NewWorktreeFields } from "../NewWorktreeFields";
import { PhoneHeader } from "./PhoneHeader";
import { phoneGroup, phoneHint, phoneLabel, phoneMainButton, phoneRow, phoneRowIcon } from "./styles";

/** A row that opens the phone's own list of choices. */
function SelectRow({
  icon,
  label,
  value,
  onChange,
  children,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  onChange: (value: string) => void;
  children: ReactNode;
}) {
  return (
    <div className={phoneGroup}>
      <label className="relative flex items-center">
        <span className="pointer-events-none absolute left-3.5">{icon}</span>
        <select
          aria-label={label}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="h-12 w-full appearance-none truncate bg-transparent pr-10 pl-11 text-base focus:outline-none"
        >
          {children}
        </select>
        <ChevronDown className="pointer-events-none absolute right-3.5 h-4 w-4 text-neutral-400" />
      </label>
    </div>
  );
}

interface PhoneNewSessionProps {
  agent: AgentSessions;
  sources: Record<string, string>;
  /** Whether a prompt is waiting for the agent that is started here. */
  promptWaiting: boolean;
  onBack: () => void;
  onStarted: () => void;
}

/** Starts an agent: which one, in which folder, and under what name. */
export function PhoneNewSession({
  agent,
  sources,
  promptWaiting,
  onBack,
  onStarted,
}: PhoneNewSessionProps) {
  const start = async () => {
    if (await agent.launchSelected(agent.selectedPreset)) onStarted();
  };

  return (
    <>
      <PhoneHeader title="New session" onBack={onBack} />
      <div className="min-h-0 flex-1 overflow-y-auto bg-neutral-50 pb-6 dark:bg-neutral-950">
        {promptWaiting && (
          <p role="status" className="bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
            Start an agent for your prompt. It is filled in once the agent runs.
          </p>
        )}

        <h2 className={phoneLabel}>Agent</h2>
        <div role="radiogroup" aria-label="Agent" className={phoneGroup}>
          {agent.presets.map((preset) => {
            const chosen = preset.id === agent.selectedPreset;
            return (
              <button
                key={preset.id}
                type="button"
                role="radio"
                aria-checked={chosen}
                disabled={!preset.available}
                onClick={() => agent.setSelectedPreset(preset.id)}
                className={phoneRow}
              >
                <AgentIcon
                  preset={preset.id}
                  label={preset.label}
                  className="h-[18px] w-[18px] shrink-0"
                />
                <span className="min-w-0 flex-1 truncate">{preset.label}</span>
                {!preset.available && <span className={phoneHint}>Not installed</span>}
                {chosen && <Check className="h-[18px] w-[18px] shrink-0" />}
              </button>
            );
          })}
        </div>

        <h2 className={phoneLabel}>Repository</h2>
        <SelectRow
          icon={<FolderGit2 className={phoneRowIcon} />}
          label="Repository"
          value={agent.selectedRepo}
          onChange={agent.setSelectedRepo}
        >
          {agent.repoOptions.map((repo) => (
            <option key={repo.value} value={repo.value}>
              {repo.label}
            </option>
          ))}
        </SelectRow>

        {agent.activeRepoWorktrees.length > 0 && (
          <>
            <h2 className={phoneLabel}>Worktree</h2>
            <SelectRow
              icon={<GitBranch className={phoneRowIcon} />}
              label="Worktree"
              value={agent.selectedWorktree}
              onChange={agent.setSelectedWorktree}
            >
              {agent.activeRepoWorktrees.map((worktree) => (
                <option key={worktree.path} value={worktree.path}>
                  {formatWorktreeOption(worktree)}
                </option>
              ))}
              {agent.canCreateWorktree && <option value={NEW_WORKTREE}>+ New worktree…</option>}
            </SelectRow>
          </>
        )}
        {agent.creatingWorktree && (
          <div className="mx-3 mt-2.5">
            <NewWorktreeFields
              large
              value={agent.newWorktree}
              repoPath={sources[agent.selectedRepo] || ""}
              branches={agent.branches}
              onChange={agent.setNewWorktree}
              onSubmit={() => void start()}
            />
          </div>
        )}

        <h2 className={phoneLabel}>Name (optional)</h2>
        <div className={phoneGroup}>
          <input
            type="text"
            enterKeyHint="done"
            value={agent.sessionName}
            onChange={(e) => agent.setSessionName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") e.currentTarget.blur();
            }}
            placeholder="Fix webhook retry"
            aria-label="Session name"
            className="h-12 w-full bg-transparent px-3.5 text-base placeholder:text-neutral-400 focus:outline-none"
          />
        </div>
      </div>

      <div className="shrink-0 space-y-2 border-t border-neutral-200 bg-white p-3 dark:border-neutral-800 dark:bg-neutral-950">
        {agent.error && (
          <p role="alert" className="text-sm text-rose-700 dark:text-rose-300">
            {agent.error}
          </p>
        )}
        <button
          type="button"
          disabled={!agent.canLaunch || !agent.sessionsLoaded}
          onClick={() => void start()}
          className={`${phoneMainButton} h-12 w-full`}
        >
          <Play className="h-4 w-4" />
          {agent.launching
            ? "Starting…"
            : agent.creatingWorktree
              ? "Create worktree and start"
              : "Start session"}
        </button>
      </div>
    </>
  );
}
