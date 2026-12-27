import type { ReactNode } from "react";
import { ChevronDown, FolderGit2, GitBranch } from "lucide-react";
import type { WorktreeInfo } from "../../api";
import { dispatchDuskCommand } from "../../keybindings";
import { useCodeWorkspace } from "../../state/codeWorkspace";

function branchLabel(wt: WorktreeInfo): string {
  return wt.branch || (wt.detached ? `detached @ ${wt.head || "?"}` : wt.name);
}

function PickerButton({
  kind,
  label,
  title,
  icon,
  children,
}: {
  kind: "repos" | "worktrees";
  label: string;
  title: string;
  icon: ReactNode;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={() => dispatchDuskCommand({ type: "palette:open", kind })}
      aria-haspopup="dialog"
      aria-label={label}
      title={title}
      className={`inline-flex h-7 items-center gap-1.5 rounded-md border border-neutral-200 bg-white px-2 text-xs text-neutral-800 transition hover:border-neutral-300 phone:h-10 phone:rounded-xl phone:px-3 phone:text-[15px] dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:border-neutral-700 ${
        // A narrow window shortens the branch, never the repository
        kind === "repos" ? "shrink-0" : "min-w-20"
      }`}
    >
      {icon}
      {children}
      <ChevronDown className="h-3 w-3 shrink-0 text-neutral-400 phone:h-4 phone:w-4" />
    </button>
  );
}

/** Repository and worktree of the Code view, in the top bar. Each opens a searchable list. */
export function CodePickers() {
  const { repoNames, selectedRepo, selectedWorktreeInfo } = useCodeWorkspace();

  return (
    <>
      {repoNames.length > 1 && selectedRepo && (
        <PickerButton
          kind="repos"
          label={`Repository: ${selectedRepo}`}
          title="Switch repository (Space g r)"
          icon={<FolderGit2 className="h-3.5 w-3.5 shrink-0 text-neutral-400" />}
        >
          <span className="max-w-24 truncate lg:max-w-40 phone:max-w-28 font-medium">{selectedRepo}</span>
        </PickerButton>
      )}
      {selectedWorktreeInfo && (
        <PickerButton
          kind="worktrees"
          label={`Worktree: ${branchLabel(selectedWorktreeInfo)}`}
          title={`${selectedWorktreeInfo.path}${
            selectedWorktreeInfo.is_runtime_active ? "\nRunning in the local runtime" : ""
          }\nSwitch worktree (Space g w)`}
          icon={
            selectedWorktreeInfo.is_runtime_active ? (
              <span className="mx-0.5 h-2 w-2 shrink-0 rounded-full bg-emerald-500" />
            ) : (
              <GitBranch className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
            )
          }
        >
          <span className="max-w-32 truncate xl:max-w-56 font-mono text-[11px] phone:max-w-none phone:text-[13px]">
            {branchLabel(selectedWorktreeInfo)}
          </span>
        </PickerButton>
      )}
    </>
  );
}
