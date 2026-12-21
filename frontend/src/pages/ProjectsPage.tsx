import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowUpRight, FolderGit2, Moon, Search, Sun, X } from "lucide-react";
import { api, type ProjectSummary } from "../api";
import { useTheme } from "../theme";

export function ProjectsPage() {
  const navigate = useNavigate();
  const { theme, toggle } = useTheme();
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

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
  }, []);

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

  return (
    <div className="min-h-screen bg-neutral-50 text-neutral-900 dark:bg-neutral-950 dark:text-neutral-100">
      <div className="mx-auto max-w-3xl px-6 pt-16 pb-24 sm:pt-24">
        <div className="mb-8 flex items-baseline justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-neutral-950 dark:text-neutral-50">
              dusk
            </h1>
            <p className="mt-1 text-sm text-neutral-500 dark:text-neutral-400">
              {loading
                ? "Loading vaults…"
                : `${projects.length} ${projects.length === 1 ? "project" : "projects"}`}
            </p>
          </div>
          <button
            type="button"
            onClick={toggle}
            aria-label="Toggle theme"
            className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-neutral-200 bg-white text-neutral-600 transition hover:border-neutral-300 hover:text-neutral-900 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-400 dark:hover:border-neutral-700 dark:hover:text-neutral-100"
          >
            {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
          </button>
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

        {error && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
            {error}
          </div>
        )}

        {!loading && !error && projects.length === 0 && (
          <div className="rounded-xl border border-dashed border-neutral-300 bg-white px-6 py-14 text-center dark:border-neutral-800 dark:bg-neutral-900/50">
            <p className="text-sm font-medium text-neutral-800 dark:text-neutral-200">
              No vaults registered yet
            </p>
            <p className="mt-2 text-sm text-neutral-500 dark:text-neutral-400">
              Run{" "}
              <code className="rounded bg-neutral-100 px-1.5 py-0.5 text-xs text-neutral-800 dark:bg-neutral-800 dark:text-neutral-200">
                dusk init
              </code>{" "}
              inside a repository to create your first project vault.
            </p>
          </div>
        )}

        {!loading && !error && projects.length > 0 && filtered.length === 0 && (
          <div className="rounded-xl border border-neutral-200 bg-white px-6 py-12 text-center text-sm text-neutral-500 dark:border-neutral-800 dark:bg-neutral-900/40 dark:text-neutral-400">
            No projects matching <span className="font-medium text-neutral-800 dark:text-neutral-200">"{query}"</span>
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
                className="group flex flex-col justify-between rounded-xl border border-neutral-200 bg-white p-5 text-left transition hover:border-neutral-400 hover:shadow-xs focus:border-neutral-500 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900/70 dark:hover:border-neutral-600"
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h2 className="truncate text-[15px] font-semibold text-neutral-950 dark:text-neutral-50">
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

                <div className="mt-5 flex items-center justify-between border-t border-neutral-100 pt-3 text-xs text-neutral-500 dark:border-neutral-800/80 dark:text-neutral-400">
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
                    <span className="ml-2 shrink-0 text-[11px] font-medium text-amber-600 dark:text-amber-400">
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
      </div>
    </div>
  );
}
