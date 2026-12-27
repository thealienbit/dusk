import type { SourceBranches } from "../api";
import type { NewWorktree } from "../state/agentSessions";

function defaultWorktreeFolder(repoPath: string, branch: string): string {
  const repoFolder = repoPath.split("/").filter(Boolean).pop() || "repo";
  return `../${repoFolder}-${branch.trim().replaceAll("/", "-")}`;
}

/** Branch, starting point and folder for a new git worktree. */
export function NewWorktreeFields({
  value,
  repoPath,
  branches,
  large = false,
  onChange,
  onSubmit,
  onCancel,
}: {
  value: NewWorktree;
  repoPath: string;
  branches: SourceBranches | null;
  /** Fields large enough to tap. */
  large?: boolean;
  onChange: (value: NewWorktree) => void;
  onSubmit?: () => void;
  onCancel?: () => void;
}) {
  const branch = value.branch.trim();
  const exists =
    branch !== "" &&
    Boolean(
      branches?.local.includes(branch) ||
        branches?.remote.includes(`${branches.remote_name}/${branch}`)
    );
  const label = `shrink-0 text-neutral-500 dark:text-neutral-400 ${
    large ? "w-20 text-[13px]" : "w-16 text-[11px]"
  }`;
  const field = `${
    large ? "h-11 rounded-xl px-3 text-base" : "rounded-md px-2 py-1 text-xs"
  } min-w-0 flex-1 border border-neutral-200 bg-white font-mono text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none disabled:opacity-60 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:placeholder:text-neutral-500`;

  return (
    <div
      onKeyDown={(e) => {
        if (e.key === "Enter" && onSubmit) {
          e.preventDefault();
          onSubmit();
        } else if (e.key === "Escape" && onCancel) {
          e.preventDefault();
          onCancel();
        }
      }}
      className="space-y-1.5 rounded-md border border-neutral-200 p-2 dark:border-neutral-800"
    >
      <label className="flex items-center gap-2">
        <span className={label}>Branch</span>
        <input
          autoFocus
          type="text"
          value={value.branch}
          onChange={(e) => onChange({ ...value, branch: e.target.value })}
          placeholder="feat/login-fix"
          spellCheck={false}
          autoCapitalize="off"
          className={field}
        />
      </label>
      <label className="flex items-center gap-2">
        <span className={label}>Start from</span>
        {exists ? (
          <span className="py-1 text-xs text-neutral-500 dark:text-neutral-400">
            Branch exists, it will be checked out
          </span>
        ) : (
          <select
            value={value.base || branches?.default || ""}
            onChange={(e) => onChange({ ...value, base: e.target.value })}
            disabled={!branches}
            className={field}
          >
            {branches && branches.local.length > 0 && (
              <optgroup label="Local">
                {branches.local.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </optgroup>
            )}
            {branches && branches.remote.length > 0 && (
              <optgroup label="Remote (as of your last fetch)">
                {branches.remote.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </optgroup>
            )}
          </select>
        )}
      </label>
      <label className="flex items-center gap-2">
        <span className={label}>Folder</span>
        <input
          type="text"
          value={value.folder ?? (branch ? defaultWorktreeFolder(repoPath, branch) : "")}
          onChange={(e) => onChange({ ...value, folder: e.target.value || null })}
          placeholder={defaultWorktreeFolder(repoPath, "<branch>")}
          title={`Relative to ${repoPath}`}
          spellCheck={false}
          autoCapitalize="off"
          className={field}
        />
      </label>
    </div>
  );
}
