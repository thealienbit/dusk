import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowUpRight,
  ChevronDown,
  ChevronRight,
  FolderGit2,
  FolderOpen,
  GitBranch,
  Moon,
  Plus,
  Search,
  Settings,
  Sun,
  Trash2,
  X,
} from "lucide-react";
import { api, type DiscoveredGitRepo, type ProjectSummary } from "../api";
import { PhoneHeader } from "../components/phone/PhoneHeader";
import { PhonePage } from "../components/phone/PhonePage";
import { PhoneSearchField } from "../components/phone/PhoneSearchField";
import {
  phoneIconButton,
  touchButton,
  touchCheck,
  touchCheckbox,
  touchField,
} from "../components/phone/styles";
import { RepoPathPicker } from "../components/RepoPathPicker";
import { usePhoneLayout, useShowMessage } from "../state/phoneLayout";
import { useTheme } from "../theme";

interface SourceDraft {
  id: number;
  path: string;
  name: string;
  branch: string;
  nameTouched: boolean;
}

function suggestSlug(rawPath: string): string {
  const cleaned = rawPath.trim().replace(/\/+$/, "");
  if (!cleaned) return "";
  const seg = cleaned.split("/").pop() || "";
  return seg
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

export function ProjectsPage() {
  const navigate = useNavigate();
  const { theme, toggle } = useTheme();
  const phone = usePhoneLayout();
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  // New project modal state
  const [modalOpen, setModalOpen] = useState(false);
  const [projectName, setProjectName] = useState("");
  const [projectNameTouched, setProjectNameTouched] = useState(false);
  const [sourceDrafts, setSourceDrafts] = useState<SourceDraft[]>([
    { id: 1, path: "", name: "", branch: "main", nameTouched: false },
  ]);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [customVaultPath, setCustomVaultPath] = useState("");
  const [initGit, setInitGit] = useState(true);
  const [pickingId, setPickingId] = useState<number | "vault" | null>(null);
  const [discoveredRepos, setDiscoveredRepos] = useState<DiscoveredGitRepo[]>([]);
  const [loadingRepos, setLoadingRepos] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const createErrorRef = useShowMessage<HTMLDivElement>(createError);
  const nextIdRef = useRef(2);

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
    api
      .projects()
      .then((res) => {
        if (active) setProjects(res.projects);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (modalOpen) {
        if (e.key === "Escape") {
          e.preventDefault();
          setModalOpen(false);
        }
        return;
      }
      if (e.key === "/" && document.activeElement !== inputRef.current) {
        e.preventDefault();
        inputRef.current?.focus();
      } else if (e.key === "Escape" && document.activeElement === inputRef.current) {
        setQuery("");
        inputRef.current?.blur();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [modalOpen]);

  const openNewProjectModal = () => {
    setProjectName("");
    setProjectNameTouched(false);
    setSourceDrafts([{ id: 1, path: "", name: "", branch: "main", nameTouched: false }]);
    nextIdRef.current = 2;
    setShowAdvanced(false);
    setCustomVaultPath("");
    setInitGit(true);
    setCreateError(null);
    setModalOpen(true);
    loadDiscoveredRepos(false);
  };

  const updateDraft = (id: number, patch: Partial<SourceDraft>) => {
    setSourceDrafts((prev) =>
      prev.map((row) => {
        if (row.id !== id) return row;
        const next = { ...row, ...patch };
        if (patch.path !== undefined && !row.nameTouched) {
          next.name = suggestSlug(patch.path);
        }
        return next;
      })
    );
    if (patch.path !== undefined && !projectNameTouched) {
      const suggested = suggestSlug(patch.path);
      if (suggested) setProjectName((cur) => cur || suggested);
    }
  };

  const addSourceRow = () => {
    const id = nextIdRef.current++;
    setSourceDrafts((prev) => [
      ...prev,
      { id, path: "", name: "", branch: "main", nameTouched: false },
    ]);
  };

  const removeSourceRow = (id: number) => {
    setSourceDrafts((prev) =>
      prev.length > 1
        ? prev.filter((r) => r.id !== id)
        : [{ id: 1, path: "", name: "", branch: "main", nameTouched: false }]
    );
  };

  const handleBrowseSource = async (id: number) => {
    setPickingId(id);
    setCreateError(null);
    try {
      const res = await api.pickFolder("Select source repository folder");
      if (!res.cancelled && res.path) {
        updateDraft(id, { path: res.path });
      }
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "Could not open folder picker");
    } finally {
      setPickingId(null);
    }
  };

  const handleBrowseVault = async () => {
    setPickingId("vault");
    setCreateError(null);
    try {
      const res = await api.pickFolder("Select custom or existing Dusk vault folder");
      if (!res.cancelled && res.path) {
        setCustomVaultPath(res.path);
        if (!projectNameTouched && !projectName.trim()) {
          setProjectName(suggestSlug(res.path));
        }
      }
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "Could not open folder picker");
    } finally {
      setPickingId(null);
    }
  };

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanedSources = sourceDrafts
      .filter((s) => s.path.trim().length > 0)
      .map((s) => ({
        path: s.path.trim(),
        name: s.name.trim() || undefined,
        branch: s.branch.trim() || "main",
      }));

    if (!projectName.trim() && cleanedSources.length === 0 && !customVaultPath.trim()) {
      setCreateError("Enter a project name or select a source repository folder.");
      return;
    }

    setCreating(true);
    setCreateError(null);
    try {
      const res = await api.createProject({
        name: projectName.trim(),
        sources: cleanedSources,
        vault_path: customVaultPath.trim() || undefined,
        init_git: initGit,
      });
      setProjects((prev) => [...prev, res.project].sort((a, b) => a.slug.localeCompare(b.slug)));
      setModalOpen(false);
      navigate(`/projects/${encodeURIComponent(res.project.slug)}`);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "Failed to create project");
    } finally {
      setCreating(false);
    }
  };

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return projects;
    return projects.filter((p) => {
      const haystack = [
        p.name,
        p.slug,
        p.vault_path,
        ...Object.keys(p.sources || {}),
        ...(p.areas || []),
      ]
        .join(" ")
        .toLowerCase();
      return needle.split(/\s+/).every((part) => haystack.includes(part));
    });
  }, [projects, query]);

  const projectCount = `${projects.length} ${projects.length === 1 ? "project" : "projects"}`;

  const list = (
    <>
      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
          {error}
        </div>
      )}
      {!loading && !error && projects.length === 0 && (
        <div className="rounded-xl border border-dashed border-neutral-300 bg-white px-6 py-14 text-center dark:border-neutral-800 dark:bg-neutral-900/50">
          <p className="text-sm font-medium text-neutral-800 dark:text-neutral-200">
            No projects registered yet
          </p>
          <p className="mt-2 text-sm text-neutral-500 dark:text-neutral-400">
            Create your first project vault right here or run{" "}
            <code className="rounded bg-neutral-100 px-1.5 py-0.5 text-xs text-neutral-800 dark:bg-neutral-800 dark:text-neutral-200">
              dusk init
            </code>{" "}
            in a terminal.
          </p>
          <button
            type="button"
            onClick={openNewProjectModal}
            className={`mt-5 inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-neutral-800 dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover ${touchButton}`}
          >
            <Plus className="h-3.5 w-3.5" />
            New Project
          </button>
        </div>
      )}
      {!loading && !error && projects.length > 0 && filtered.length === 0 && (
        <div className="rounded-xl border border-neutral-200 bg-white px-6 py-12 text-center text-sm text-neutral-500 dark:border-neutral-800 dark:bg-neutral-900/40 dark:text-neutral-400">
          No projects matching{" "}
          <span className="font-medium text-neutral-800 dark:text-neutral-200">"{query}"</span>
        </div>
      )}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {filtered.map((project) => {
          const stats = project.stats;
          const sourceNames = Object.keys(project.sources || {});
          const hasIssues =
            !project.vault_exists ||
            (stats?.stale_pages ?? 0) > 0 ||
            (stats?.unresolved_links ?? 0) > 0;
          return (
            <button
              key={project.slug}
              type="button"
              onClick={() => navigate(`/projects/${encodeURIComponent(project.slug)}`)}
              className="group flex flex-col justify-between rounded-xl border border-neutral-200 bg-white p-5 text-left transition hover:border-neutral-400 hover:shadow-xs focus:border-neutral-500 focus:outline-none phone:p-4 dark:border-neutral-800 dark:bg-neutral-900/70 dark:hover:border-neutral-600"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h2 className="truncate text-[15px] font-semibold text-neutral-950 phone:text-[17px] dark:text-neutral-50">
                      {project.name}
                    </h2>
                    <p className="mt-0.5 truncate font-mono text-xs text-neutral-400 dark:text-neutral-500">
                      {project.vault_path}
                    </p>
                  </div>
                  <ArrowUpRight className="h-4 w-4 shrink-0 text-neutral-300 transition group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-neutral-700 dark:text-neutral-600 dark:group-hover:text-neutral-200" />
                </div>
                {sourceNames.length > 0 && (
                  <div className="mt-3.5 flex flex-wrap items-center gap-1.5">
                    {sourceNames.map((repo) => (
                      <span
                        key={repo}
                        className="inline-flex items-center gap-1 rounded bg-neutral-100 px-2 py-0.5 font-mono text-[11px] text-neutral-600 dark:bg-neutral-800/80 dark:text-neutral-300"
                      >
                        <FolderGit2 className="h-3 w-3 text-neutral-400" />
                        {repo}
                      </span>
                    ))}
                  </div>
                )}
              </div>
              <div className="mt-5 flex items-center justify-between border-t border-neutral-100 pt-3 text-xs text-neutral-500 phone:mt-3 phone:text-[13px] dark:border-neutral-800/80 dark:text-neutral-400">
                {stats ? (
                  <span className="truncate">
                    {stats.total_pages} {stats.total_pages === 1 ? "page" : "pages"}
                    {stats.active_epics > 0 ? ` · ${stats.active_epics} active epics` : ""}
                    {stats.active_tasks > 0 ? ` · ${stats.active_tasks} tasks` : ""}
                  </span>
                ) : (
                  <span className="text-rose-600 dark:text-rose-400">Vault missing</span>
                )}
                {hasIssues && stats && (
                  <span className="ml-2 shrink-0 text-[11px] font-medium text-amber-600 phone:text-[13px] dark:text-amber-400">
                    {stats.unresolved_links > 0
                      ? `${stats.unresolved_links} broken`
                      : `${stats.stale_pages} stale`}
                  </span>
                )}
              </div>
            </button>
          );
        })}
      </div>
    </>
  );

  const newProjectDialog = modalOpen && (
    <div
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) setModalOpen(false);
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-xs phone:absolute phone:p-0"
    >
      <div className="flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-neutral-200 bg-white shadow-2xl phone:h-full phone:max-h-none phone:max-w-none phone:rounded-none phone:border-0 dark:border-neutral-800 dark:bg-neutral-950">
        <div className="flex items-center justify-between border-b border-neutral-200 px-5 py-4 phone:py-1.5 phone:pr-2 phone:pl-4 dark:border-neutral-800">
          <div>
            <h2 className="text-sm font-semibold text-neutral-950 phone:text-[17px] dark:text-neutral-50">
              New Project
            </h2>
            <p className="mt-0.5 text-xs text-neutral-500 phone:hidden dark:text-neutral-400">
              Initialize a Dusk vault and link one or more local source repositories.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setModalOpen(false)}
            aria-label="Close modal"
            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-neutral-400 transition hover:bg-neutral-100 hover:text-neutral-800 phone:h-11 phone:w-11 dark:hover:bg-neutral-800 dark:hover:text-neutral-200"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <form onSubmit={handleCreateProject} className="flex min-h-0 flex-1 flex-col">
          <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5 phone:min-h-0 phone:px-4 phone:py-4">
            {/* Project name */}
            <div>
              <label className="block text-xs font-medium text-neutral-700 phone:text-sm dark:text-neutral-300">
                Project name
              </label>
              <input
                type="text"
                autoFocus={!phone} // the keyboard would hide the repositories below
                value={projectName}
                onChange={(e) => {
                  setProjectNameTouched(true);
                  setProjectName(e.target.value);
                }}
                placeholder="e.g. payments-platform, my-app"
                className={`mt-1.5 w-full rounded-lg border border-neutral-200 bg-white px-3 py-2 text-sm text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-100 ${touchField}`}
              />
              <p className="mt-1 font-mono text-[11px] text-neutral-400 phone:text-xs phone:[overflow-wrap:anywhere] phone:text-neutral-500">
                Vault location:{" "}
                {customVaultPath.trim()
                  ? customVaultPath.trim()
                  : `~/.dusk/vaults/${suggestSlug(projectName) || "<slug>"}`}
              </p>
            </div>
            {/* Source repositories */}
            <div>
              <div className="flex items-center justify-between">
                <label className="block text-xs font-medium text-neutral-700 phone:text-sm dark:text-neutral-300">
                  Source repositories
                </label>
                <button
                  type="button"
                  onClick={addSourceRow}
                  className="inline-flex items-center gap-1 text-xs font-medium text-neutral-600 transition hover:text-neutral-950 phone:min-h-11 phone:text-sm dark:text-neutral-400 dark:hover:text-neutral-100"
                >
                  <Plus className="h-3 w-3" />
                  Add repo
                </button>
              </div>
              <div className="mt-2 space-y-2.5">
                {sourceDrafts.map((row) => (
                  <div
                    key={row.id}
                    className="rounded-xl border border-neutral-200 bg-neutral-50/70 p-3 dark:border-neutral-800 dark:bg-neutral-900/50"
                  >
                    <div className="flex items-start gap-2">
                      <RepoPathPicker
                        value={row.path}
                        onChange={(val) => updateDraft(row.id, { path: val })}
                        onSelectRepo={(repo) => {
                          updateDraft(row.id, {
                            path: repo.path,
                            name: row.nameTouched ? row.name : repo.slug,
                            branch: repo.default_branch || "main",
                          });
                          if (!projectNameTouched) {
                            setProjectName((cur) => cur || repo.slug);
                          }
                        }}
                        onBrowse={() => void handleBrowseSource(row.id)}
                        browsing={pickingId === row.id}
                        repos={discoveredRepos}
                        loadingRepos={loadingRepos}
                        onRefreshRepos={() => loadDiscoveredRepos(true)}
                        excludePaths={sourceDrafts
                          .filter((other) => other.id !== row.id && other.path.trim())
                          .map((other) => other.path.trim())}
                      />
                      {sourceDrafts.length > 1 && (
                        <button
                          type="button"
                          onClick={() => removeSourceRow(row.id)}
                          title="Remove repository"
                      aria-label="Remove repository"
                          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-neutral-400 hover:bg-neutral-200/70 hover:text-rose-600 phone:h-12 phone:w-11 dark:hover:bg-neutral-800 dark:hover:text-rose-400"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                    <div className="mt-2 grid grid-cols-2 gap-2">
                      <div>
                        <label className="block text-[10.5px] text-neutral-400 phone:text-[13px] phone:text-neutral-500">
                          Source name
                        </label>
                        <input
                          type="text"
                          value={row.name}
                          onChange={(e) =>
                            updateDraft(row.id, { name: e.target.value, nameTouched: true })
                          }
                          placeholder="auto from folder"
                          className={`mt-0.5 w-full rounded-md border border-neutral-200 bg-white px-2 py-1 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 ${touchField}`}
                        />
                      </div>
                      <div>
                        <label className="flex items-center gap-1 text-[10.5px] text-neutral-400 phone:text-[13px] phone:text-neutral-500">
                          <GitBranch className="h-2.5 w-2.5" />
                          Tracked branch
                        </label>
                        <input
                          type="text"
                          value={row.branch}
                          onChange={(e) => updateDraft(row.id, { branch: e.target.value })}
                          placeholder="main"
                          className={`mt-0.5 w-full rounded-md border border-neutral-200 bg-white px-2 py-1 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 ${touchField}`}
                        />
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
            {/* Advanced options (custom / existing vault folder & git init) */}
            <div className="border-t border-neutral-200/80 pt-3 dark:border-neutral-800">
              <button
                type="button"
                onClick={() => setShowAdvanced((v) => !v)}
                className="inline-flex items-center gap-1 text-xs font-medium text-neutral-500 transition hover:text-neutral-900 phone:min-h-11 phone:text-sm dark:text-neutral-400 dark:hover:text-neutral-100"
              >
                {showAdvanced ? (
                  <ChevronDown className="h-3.5 w-3.5" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5" />
                )}
                Advanced (custom / existing vault path)
              </button>
              {showAdvanced && (
                <div className="mt-3 space-y-3 rounded-xl border border-neutral-200 bg-neutral-50/60 p-3.5 dark:border-neutral-800 dark:bg-neutral-900/40">
                  <div>
                    <label className="block text-xs font-medium text-neutral-700 phone:text-sm dark:text-neutral-300">
                      Custom or existing vault folder (optional)
                    </label>
                    <div className="mt-1.5 flex gap-2">
                      <input
                        type="text"
                        value={customVaultPath}
                        onChange={(e) => setCustomVaultPath(e.target.value)}
                        placeholder="Leave blank for app-managed ~/.dusk/vaults/<slug>"
                        className={`min-w-0 flex-1 rounded-md border border-neutral-200 bg-white px-2.5 py-1.5 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 ${touchField}`}
                      />
                      <button
                        type="button"
                        disabled={pickingId !== null}
                        onClick={() => void handleBrowseVault()}
                        className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-neutral-200 bg-white px-2.5 py-1.5 text-xs font-medium text-neutral-700 transition hover:bg-neutral-100 disabled:opacity-50 phone:hidden dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                        {pickingId === "vault" ? "Opening…" : "Browse…"}
                      </button>
                    </div>
                    <p className="mt-1 text-[11px] text-neutral-400 phone:text-[13px] phone:text-neutral-500">
                      Pointing at an existing Dusk vault attaches it without overwriting files.
                    </p>
                  </div>
                  <label className={`flex cursor-pointer items-center gap-2 text-xs text-neutral-600 select-none dark:text-neutral-400 ${touchCheck}`}>
                    <input
                      type="checkbox"
                      checked={initGit}
                      onChange={(e) => setInitGit(e.target.checked)}
                      className={`h-3.5 w-3.5 rounded border-neutral-300 accent-neutral-900 dark:border-neutral-700 dark:accent-neutral-100 ${touchCheckbox}`}
                    />
                    <span>Initialize git repository with Dusk audit-gated push hook</span>
                  </label>
                </div>
              )}
            </div>
            {createError && (
              <div
                ref={createErrorRef}
                className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700 phone:text-sm dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300"
              >
                {createError}
              </div>
            )}
          </div>
          <div className="flex items-center justify-end gap-2 border-t border-neutral-200 bg-neutral-50/70 px-5 py-3 phone:px-3 phone:py-2 phone:*:flex-1 dark:border-neutral-800 dark:bg-neutral-900/50">
            <button
              type="button"
              onClick={() => setModalOpen(false)}
              className={`rounded-md border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-600 transition hover:bg-neutral-100 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:bg-neutral-800 ${touchButton}`}
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={creating}
              className={`inline-flex items-center gap-1.5 rounded-md bg-neutral-900 px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-neutral-800 disabled:opacity-50 dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover ${touchButton}`}
            >
              <Plus className="h-3.5 w-3.5" />
              {creating ? "Creating…" : "Create Project"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );

  if (phone) {
    return (
      <PhonePage>
        <PhoneHeader title="Projects" subtitle={loading ? "Loading vaults…" : projectCount}>
          <button
            type="button"
            onClick={openNewProjectModal}
            aria-label="New project"
            className={phoneIconButton}
          >
            <Plus className="h-5 w-5" />
          </button>
          <Link to="/settings" aria-label="Settings" className={phoneIconButton}>
            <Settings className="h-5 w-5" />
          </Link>
        </PhoneHeader>
        <div className="shrink-0 border-b border-neutral-200 bg-white px-3 py-2 dark:border-neutral-800 dark:bg-neutral-950">
          <PhoneSearchField
            value={query}
            placeholder="Search projects"
            onChange={setQuery}
            onSubmit={() => (document.activeElement as HTMLElement | null)?.blur()}
          />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-3 py-3">{list}</div>
        {newProjectDialog}
      </PhonePage>
    );
  }

  return (
    <div className="min-h-screen bg-neutral-50 text-neutral-900 dark:bg-neutral-950 dark:text-neutral-100">
      <div className="mx-auto max-w-3xl px-6 pt-16 pb-24 sm:pt-24">
        <div className="mb-8 flex items-baseline justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-neutral-950 dark:text-neutral-50">
              dusk
            </h1>
            <p className="mt-1 text-sm text-neutral-500 dark:text-neutral-400">
              {loading ? "Loading vaults…" : projectCount}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={openNewProjectModal}
              className="inline-flex h-8 items-center gap-1.5 rounded-md bg-neutral-900 px-3 text-xs font-medium text-white transition hover:bg-neutral-800 dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>New Project</span>
            </button>
            <Link
              to="/settings"
              title="Settings"
              aria-label="Settings"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-neutral-200 bg-white text-neutral-600 transition hover:border-neutral-300 hover:text-neutral-900 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-400 dark:hover:border-neutral-700 dark:hover:text-neutral-100"
            >
              <Settings className="h-4 w-4" />
            </Link>
            <button
              type="button"
              onClick={toggle}
              aria-label="Toggle theme"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-neutral-200 bg-white text-neutral-600 transition hover:border-neutral-300 hover:text-neutral-900 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-400 dark:hover:border-neutral-700 dark:hover:text-neutral-100"
            >
              {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
            </button>
          </div>
        </div>

        {/* Search bar */}
        <div className="relative mb-8">
          <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-neutral-400" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search projects by name, repo, or path…"
            className="w-full rounded-lg border border-neutral-200 bg-white py-2.5 pr-16 pl-10 text-sm text-neutral-900 placeholder:text-neutral-400 shadow-2xs transition focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-100 dark:placeholder:text-neutral-500 dark:focus:border-neutral-600"
          />
          {query ? (
            <button
              type="button"
              onClick={() => setQuery("")}
              aria-label="Clear search"
              className="absolute top-1/2 right-3 -translate-y-1/2 rounded p-0.5 text-neutral-400 hover:text-neutral-700 dark:hover:text-neutral-200"
            >
              <X className="h-4 w-4" />
            </button>
          ) : (
            <kbd className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 rounded border border-neutral-200 bg-neutral-50 px-1.5 py-0.5 text-[11px] font-medium text-neutral-400 dark:border-neutral-800 dark:bg-neutral-950 dark:text-neutral-500">
              /
            </kbd>
          )}
        </div>

        {list}
      </div>

      {newProjectDialog}
    </div>
  );
}
