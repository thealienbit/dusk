import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Check, FolderGit2, GitBranch, Plus, Trash2 } from "lucide-react";
import {
  api,
  type DiscoveredGitRepo,
  type ProjectSummary,
  type SourceDetail,
  type WorktreeInfo,
} from "../api";
import { touchButton, touchCheck, touchCheckbox, touchField } from "../components/phone/styles";
import { RepoPathPicker } from "../components/RepoPathPicker";
import { useShowMessage } from "../state/phoneLayout";
import { useProjectHistory } from "./ProjectLayout";

function suggestNameFromPath(rawPath: string): string {
  const cleaned = rawPath.trim().replace(/\/+$/, "");
  if (!cleaned) return "";
  const seg = cleaned.split("/").pop() || "";
  return seg
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

export function SourcesView() {
  const { slug = "" } = useParams();
  const { refreshTree } = useProjectHistory();

  const [project, setProject] = useState<ProjectSummary | null>(null);
  const [worktreesByRepo, setWorktreesByRepo] = useState<Record<string, WorktreeInfo[]>>({});
  const [discoveredRepos, setDiscoveredRepos] = useState<DiscoveredGitRepo[]>([]);
  const [loadingRepos, setLoadingRepos] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [repoPath, setRepoPath] = useState("");
  const [repoName, setRepoName] = useState("");
  const [repoBranch, setRepoBranch] = useState("main");
  const [nameTouched, setNameTouched] = useState(false);
  const [addArea, setAddArea] = useState(true);
  const [picking, setPicking] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const formErrorRef = useShowMessage<HTMLParagraphElement>(formError);
  const [removing, setRemoving] = useState<string | null>(null);
  const [branchDrafts, setBranchDrafts] = useState<Record<string, string>>({});
  const [savingBranch, setSavingBranch] = useState<string | null>(null);
  const [savedBranch, setSavedBranch] = useState<string | null>(null);

  const hydrateDrafts = (proj: ProjectSummary) => {
    const drafts: Record<string, string> = {};
    const details = proj.source_details || {};
    for (const [k, path] of Object.entries(proj.sources || {})) {
      drafts[k] = details[k]?.branch || "main";
      void path;
    }
    setBranchDrafts(drafts);
  };

  const loadDiscoveredRepos = (refresh = false) => {
    setLoadingRepos(true);
    api
      .discoverGitRepos(refresh)
      .then((res) => setDiscoveredRepos(res.repos || []))
      .catch(() => {})
      .finally(() => setLoadingRepos(false));
  };

  useEffect(() => {
    let active = true;
    setError(null);
    loadDiscoveredRepos(false);
    Promise.all([api.dashboard(slug), api.projectWorktrees(slug).catch(() => ({ repos: {} }))])
      .then(([res, wtRes]) => {
        if (!active) return;
        setProject(res.project);
        setWorktreesByRepo(wtRes.repos || {});
        hydrateDrafts(res.project);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [slug]);

  const handlePathChange = (value: string) => {
    setRepoPath(value);
    if (!nameTouched) {
      setRepoName(suggestNameFromPath(value));
    }
  };

  const handleBrowse = async () => {
    setPicking(true);
    setFormError(null);
    try {
      const res = await api.pickFolder();
      if (!res.cancelled && res.path) {
        setRepoPath(res.path);
        if (!nameTouched) {
          setRepoName(suggestNameFromPath(res.path));
        }
      }
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not open folder picker");
    } finally {
      setPicking(false);
    }
  };

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!repoPath.trim()) return;
    setSubmitting(true);
    setFormError(null);
    try {
      const res = await api.addSource(slug, {
        name: repoName.trim() || undefined,
        path: repoPath.trim(),
        branch: repoBranch.trim() || "main",
        add_area: addArea,
      });
      setProject(res.project);
      hydrateDrafts(res.project);
      api
        .projectWorktrees(slug)
        .then((wt) => setWorktreesByRepo(wt.repos || {}))
        .catch(() => {});
      setRepoPath("");
      setRepoName("");
      setRepoBranch("main");
      setNameTouched(false);
      refreshTree();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to add source repository");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveBranch = async (name: string) => {
    const nextBranch = (branchDrafts[name] || "").trim();
    if (!nextBranch) return;
    setSavingBranch(name);
    setFormError(null);
    try {
      const res = await api.updateSource(slug, name, { branch: nextBranch });
      setProject(res.project);
      hydrateDrafts(res.project);
      setSavedBranch(name);
      setTimeout(() => setSavedBranch((cur) => (cur === name ? null : cur)), 1600);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to update tracked branch");
    } finally {
      setSavingBranch(null);
    }
  };

  const handleRemove = async (name: string) => {
    setRemoving(name);
    setFormError(null);
    try {
      const res = await api.removeSource(slug, name);
      setProject(res.project);
      hydrateDrafts(res.project);
      refreshTree();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to remove source repository");
    } finally {
      setRemoving(null);
    }
  };

  if (error) {
    return (
      <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
        {error}
      </div>
    );
  }

  if (!project) {
    return <p className="text-sm text-neutral-400">Loading…</p>;
  }

  const entries: Array<[string, SourceDetail]> = Object.entries(project.sources || {})
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([name, path]) => [
      name,
      project.source_details?.[name] || { path, branch: "main", remote: "origin" },
    ]);

  return (
    <div className="space-y-8 phone:space-y-6">
      <header className="border-b border-neutral-200 pb-5 phone:hidden dark:border-neutral-800">
        <h1 className="text-xl font-semibold tracking-tight text-neutral-950 dark:text-neutral-50">
          Source Repositories
        </h1>
        <p className="mt-1 text-sm text-neutral-500">
          Shared documentation (<code className="text-xs">systems/</code>,{" "}
          <code className="text-xs">reference/</code>, <code className="text-xs">decisions/</code>)
          audits directly against each repository's tracked branch (
          <code className="text-xs">origin/&lt;branch&gt;</code>) without switching your local
          checkout. Local <code className="text-xs">work/</code> stays tied to your active worktree.
        </p>
      </header>

      {/* Current sources */}
      <section>
        <div className="mb-3 flex items-baseline justify-between phone:hidden">
          <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
            Linked Repositories
          </h2>
          <span className="text-xs text-neutral-400">{entries.length}</span>
        </div>

        {entries.length === 0 ? (
          <div className="rounded-xl border border-dashed border-neutral-300 px-6 py-10 text-center text-sm text-neutral-500 dark:border-neutral-800 dark:text-neutral-400">
            No source repositories linked yet. Add one below to enable branch-tracked drift checks
            and commit validation.
          </div>
        ) : (
          <div className="divide-y divide-neutral-200 rounded-xl border border-neutral-200 bg-white dark:divide-neutral-800 dark:border-neutral-800 dark:bg-neutral-900/50">
            {entries.map(([name, detail]) => {
              const draft = branchDrafts[name] ?? detail.branch;
              const isModified = draft.trim() !== detail.branch && draft.trim().length > 0;
              const worktrees = worktreesByRepo[name] || [];
              return (
                <div key={name} className="px-4 py-3.5">
                  <div className="flex flex-wrap items-center justify-between gap-4 phone:flex-col phone:flex-nowrap phone:items-stretch phone:gap-3">
                    <div className="flex min-w-0 flex-1 items-center gap-3">
                      <FolderGit2 className="h-4 w-4 shrink-0 text-neutral-400" />
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-sm font-medium text-neutral-950 dark:text-neutral-50">
                            {name}
                          </span>
                          {worktrees.length > 1 && (
                            <span className="rounded-full bg-neutral-100 px-2 py-0.5 font-mono text-[10px] text-neutral-600 dark:bg-neutral-800 dark:text-neutral-300">
                              {worktrees.length} worktrees
                            </span>
                          )}
                        </div>
                        <div className="truncate font-mono text-xs text-neutral-500 phone:[overflow-wrap:anywhere] phone:whitespace-normal">
                          {detail.path}
                        </div>
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center gap-2 phone:flex-wrap">
                      <div
                        className={`inline-flex items-center gap-1.5 rounded-md border border-neutral-200 bg-neutral-50 px-2 py-1 phone:basis-full dark:border-neutral-800 dark:bg-neutral-950 ${touchField}`}
                      >
                        <GitBranch className="h-3.5 w-3.5 text-neutral-400" />
                        <span className="font-mono text-[11px] text-neutral-400 phone:text-[15px]">
                          {detail.remote}/
                        </span>
                        <input
                          type="text"
                          value={draft}
                          onChange={(e) =>
                            setBranchDrafts((prev) => ({ ...prev, [name]: e.target.value }))
                          }
                          onKeyDown={(e) => {
                            if (e.key === "Enter" && isModified) {
                              e.preventDefault();
                              void handleSaveBranch(name);
                            }
                          }}
                          aria-label={`Tracked branch for ${name}`}
                          className="w-24 bg-transparent font-mono text-xs text-neutral-900 focus:outline-none phone:w-full phone:min-w-0 phone:flex-1 phone:self-stretch dark:text-neutral-100"
                        />
                      </div>

                      {isModified && (
                        <button
                          type="button"
                          onClick={() => void handleSaveBranch(name)}
                          disabled={savingBranch === name}
                          className={`rounded-md bg-neutral-900 px-2.5 py-1 text-xs font-medium text-white transition hover:bg-neutral-800 disabled:opacity-40 phone:flex-1 dark:bg-solid dark:text-neutral-950 ${touchButton}`}
                        >
                          {savingBranch === name ? "Saving…" : "Save"}
                        </button>
                      )}

                      {savedBranch === name && !isModified && (
                        <span className="inline-flex items-center gap-1 text-xs text-emerald-600 dark:text-emerald-400">
                          <Check className="h-3 w-3" />
                        </span>
                      )}

                      <button
                        type="button"
                        onClick={() => void handleRemove(name)}
                        disabled={removing === name}
                        title={`Remove ${name}`}
                        className={`inline-flex shrink-0 items-center gap-1 rounded-md border border-neutral-200 px-2.5 py-1 text-xs text-neutral-500 transition hover:border-rose-300 hover:text-rose-600 disabled:opacity-40 phone:flex-1 dark:border-neutral-800 dark:text-neutral-400 dark:hover:border-rose-900 dark:hover:text-rose-400 ${touchButton}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        {removing === name ? "Removing…" : "Remove"}
                      </button>
                    </div>
                  </div>

                  {worktrees.length > 1 && (
                    <div className="mt-3 ml-7 space-y-1 border-l border-neutral-200 pl-3 phone:hidden dark:border-neutral-800">
                      {worktrees.map((wt) => (
                        <div
                          key={wt.path}
                          className="flex flex-wrap items-center gap-2 text-xs text-neutral-500 dark:text-neutral-400"
                        >
                          <GitBranch className="h-3 w-3 shrink-0 text-neutral-400" />
                          <span className="font-mono font-medium text-neutral-800 dark:text-neutral-200">
                            {wt.branch || (wt.detached ? "detached" : wt.name)}
                          </span>
                          {wt.is_main && (
                            <span className="rounded bg-neutral-100 px-1.5 py-0.2 font-mono text-[10px] text-neutral-500 dark:bg-neutral-800">
                              root
                            </span>
                          )}
                          <span className="truncate font-mono text-[11px] text-neutral-400">
                            {wt.path}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Add new source */}
      <section>
        <h2 className="mb-3 text-sm font-semibold text-neutral-900 dark:text-neutral-100">
          Add Source Repository
        </h2>
        <form
          onSubmit={handleAdd}
          className="space-y-4 rounded-xl border border-neutral-200 bg-neutral-50/60 p-5 phone:border-0 phone:bg-transparent phone:p-0 dark:border-neutral-800 dark:bg-neutral-900/40"
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-12">
            <div className="sm:col-span-6">
              <label className="block text-xs font-medium text-neutral-700 phone:text-sm dark:text-neutral-300">
                Local repository folder
              </label>
              <div className="mt-1.5">
                <RepoPathPicker
                  value={repoPath}
                  onChange={handlePathChange}
                  onSelectRepo={(repo) => {
                    setRepoPath(repo.path);
                    if (!nameTouched) setRepoName(repo.slug);
                    setRepoBranch(repo.default_branch || "main");
                  }}
                  onBrowse={() => void handleBrowse()}
                  browsing={picking}
                  repos={discoveredRepos}
                  loadingRepos={loadingRepos}
                  onRefreshRepos={() => loadDiscoveredRepos(true)}
                  excludePaths={entries.map(([, d]) => d.path)}
                />
              </div>
            </div>

            <div className="sm:col-span-3">
              <label className="block text-xs font-medium text-neutral-700 phone:text-sm dark:text-neutral-300">
                Source name
              </label>
              <input
                type="text"
                value={repoName}
                onChange={(e) => {
                  setNameTouched(true);
                  setRepoName(e.target.value);
                }}
                placeholder="my-service"
                className={`mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 ${touchField}`}
              />
            </div>

            <div className="sm:col-span-3">
              <label className="block text-xs font-medium text-neutral-700 phone:text-sm dark:text-neutral-300">
                Tracked branch
              </label>
              <input
                type="text"
                value={repoBranch}
                onChange={(e) => setRepoBranch(e.target.value)}
                placeholder="main"
                className={`mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 ${touchField}`}
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <label
              className={`flex cursor-pointer items-center gap-2 text-xs text-neutral-600 select-none dark:text-neutral-400 ${touchCheck}`}
            >
              <input
                type="checkbox"
                checked={addArea}
                onChange={(e) => setAddArea(e.target.checked)}
                className={`h-3.5 w-3.5 rounded border-neutral-300 accent-neutral-900 dark:border-neutral-700 dark:accent-neutral-100 ${touchCheckbox}`}
              />
              <span>
                Also add <code className="font-mono">systems/{repoName || "<name>"}/</code> area
              </span>
            </label>

            <button
              type="submit"
              disabled={submitting || !repoPath.trim()}
              className={`inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-neutral-800 disabled:opacity-40 phone:w-full dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover ${touchButton}`}
            >
              <Plus className="h-3.5 w-3.5" />
              {submitting ? "Adding…" : "Add Repository"}
            </button>
          </div>

          {formError && (
            <p ref={formErrorRef} className="text-xs text-rose-600 phone:text-sm dark:text-rose-400">
              {formError}
            </p>
          )}
        </form>
      </section>
    </div>
  );
}
