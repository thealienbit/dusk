import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type DashboardData } from "../api";
import { PhoneRecords } from "../components/phone/PhoneRecords";
import { touchStat } from "../components/phone/styles";
import { splitPath } from "../state/paths";
import { usePhoneLayout } from "../state/phoneLayout";

function pageHref(slug: string, path: string) {
  return `/projects/${encodeURIComponent(slug)}/page/${path
    .split("/")
    .map(encodeURIComponent)
    .join("/")}`;
}

const pageName = (path: string) => splitPath(path.replace(/\.md$/, "")).name;

function StatusPill({ status }: { status?: string | null }) {
  if (!status) return <span className="text-neutral-400 phone:hidden">—</span>;
  const tones: Record<string, string> = {
    active: "text-neutral-900 bg-neutral-200/80 dark:text-neutral-100 dark:bg-neutral-800",
    done: "text-emerald-700 bg-emerald-50 dark:text-emerald-300 dark:bg-emerald-950/50",
    accepted: "text-emerald-700 bg-emerald-50 dark:text-emerald-300 dark:bg-emerald-950/50",
    blocked: "text-rose-700 bg-rose-50 dark:text-rose-300 dark:bg-rose-950/50",
    paused: "text-amber-700 bg-amber-50 dark:text-amber-300 dark:bg-amber-950/50",
    superseded: "text-amber-700 bg-amber-50 dark:text-amber-300 dark:bg-amber-950/50",
  };
  return (
    <span
      className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-medium ${
        tones[status] || "text-neutral-600 bg-neutral-100 dark:text-neutral-400 dark:bg-neutral-800/70"
      }`}
    >
      {status}
    </span>
  );
}

function Freshness({ row }: { row: DashboardData["freshness"][number] }) {
  return row.is_stale ? (
    <span className="font-medium text-amber-600 phone:text-[13px] dark:text-amber-400">
      Stale ({row.age_days}d / {row.ttl_days}d)
    </span>
  ) : (
    <span className="text-emerald-600 phone:text-[13px] dark:text-emerald-400">Fresh</span>
  );
}

export function DashboardView() {
  const { slug = "" } = useParams();
  const phone = usePhoneLayout();
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setData(null);
    setError(null);
    api
      .dashboard(slug)
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [slug]);

  if (error) {
    return (
      <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
        {error}
      </div>
    );
  }

  if (!data) {
    return <p className="text-sm text-neutral-400">Loading…</p>;
  }

  const { project, epics, tasks, freshness, decisions } = data;
  const stats = project.stats;

  return (
    <div className="space-y-10 phone:space-y-7">
      <header className="border-b border-neutral-200 pb-6 phone:border-0 phone:pb-0 dark:border-neutral-800">
        <h1 className="text-2xl font-semibold tracking-tight text-neutral-950 phone:hidden dark:text-neutral-50">
          {project.name}
        </h1>
        <p className="mt-1 font-mono text-xs text-neutral-500 phone:hidden">{project.vault_path}</p>

        {stats && (
          <div className="mt-6 grid grid-cols-2 gap-6 sm:grid-cols-5 phone:mt-0 phone:grid-cols-3 phone:gap-2">
            <div className={touchStat}>
              <div className="text-[11px] font-medium tracking-wide text-neutral-400 uppercase">Pages</div>
              <div className="mt-1 text-xl font-semibold text-neutral-950 dark:text-neutral-50">
                {stats.total_pages}
              </div>
            </div>
            <div className={touchStat}>
              <div className="text-[11px] font-medium tracking-wide text-neutral-400 uppercase">Active Epics</div>
              <div className="mt-1 text-xl font-semibold text-neutral-950 dark:text-neutral-50">
                {stats.active_epics}
              </div>
            </div>
            <div className={touchStat}>
              <div className="text-[11px] font-medium tracking-wide text-neutral-400 uppercase">Active Tasks</div>
              <div className="mt-1 text-xl font-semibold text-neutral-950 dark:text-neutral-50">
                {stats.active_tasks}
              </div>
            </div>
            <div className={touchStat}>
              <div className="text-[11px] font-medium tracking-wide text-neutral-400 uppercase">Stale Docs</div>
              <div
                className={`mt-1 text-xl font-semibold ${
                  stats.stale_pages > 0
                    ? "text-amber-600 dark:text-amber-400"
                    : "text-neutral-950 dark:text-neutral-50"
                }`}
              >
                {stats.stale_pages}
              </div>
            </div>
            <div className={touchStat}>
              <div className="text-[11px] font-medium tracking-wide text-neutral-400 uppercase">Broken Links</div>
              <div
                className={`mt-1 text-xl font-semibold ${
                  stats.unresolved_links > 0
                    ? "text-rose-600 dark:text-rose-400"
                    : "text-neutral-950 dark:text-neutral-50"
                }`}
              >
                {stats.unresolved_links}
              </div>
            </div>
          </div>
        )}
      </header>

      {/* Linked Source Repositories. On a phone, the More tab shows them. */}
      <section className="phone:hidden">
        <div className="mb-3 flex items-baseline justify-between">
          <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
            Source Repositories
          </h2>
          <Link
            to={`/projects/${encodeURIComponent(slug)}/sources`}
            className="text-xs font-medium text-neutral-500 underline-offset-2 hover:text-neutral-900 hover:underline dark:text-neutral-400 dark:hover:text-neutral-100"
          >
            Manage
          </Link>
        </div>
        {Object.keys(project.sources || {}).length === 0 ? (
          <p className="text-sm text-neutral-400">
            No source repositories linked.{" "}
            <Link
              to={`/projects/${encodeURIComponent(slug)}/sources`}
              className="text-neutral-700 underline underline-offset-2 dark:text-neutral-200"
            >
              Add one
            </Link>
            .
          </p>
        ) : (
          <div className="divide-y divide-neutral-100 rounded-lg border border-neutral-200 dark:divide-neutral-800/80 dark:border-neutral-800">
            {Object.entries(project.sources).map(([repoName, repoPath]) => (
              <div key={repoName} className="flex items-center justify-between gap-4 px-3.5 py-2.5 text-sm">
                <span className="font-mono font-medium text-neutral-900 dark:text-neutral-100">
                  {repoName}
                </span>
                <span className="truncate font-mono text-xs text-neutral-500">{repoPath}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Epics */}
      <section>
        <div className="mb-3 flex items-baseline justify-between">
          <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">Epics</h2>
          <span className="text-xs text-neutral-400">{epics.length}</span>
        </div>
        {epics.length === 0 ? (
          <p className="text-sm text-neutral-400">No epics in work/ yet.</p>
        ) : phone ? (
          <PhoneRecords
            records={epics.map((row) => ({
              key: row.path,
              to: pageHref(slug, row.path),
              title: pageName(row.path),
              badge: <StatusPill status={row.status} />,
              detail: row.updated && `Updated ${row.updated}`,
            }))}
          />
        ) : (
          <div className="overflow-x-auto rounded-lg border border-neutral-200 dark:border-neutral-800">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-neutral-200 bg-neutral-50/70 text-[11px] font-medium tracking-wide text-neutral-500 uppercase dark:border-neutral-800 dark:bg-neutral-900/50">
                  <th className="px-3.5 py-2">Epic</th>
                  <th className="px-3.5 py-2">Status</th>
                  <th className="px-3.5 py-2">Owner</th>
                  <th className="px-3.5 py-2">Updated</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-neutral-100 dark:divide-neutral-800/80">
                {epics.map((row) => (
                  <tr key={row.path} className="hover:bg-neutral-50 dark:hover:bg-neutral-900/40">
                    <td className="px-3.5 py-2.5 font-medium">
                      <Link
                        to={pageHref(slug, row.path)}
                        className="text-neutral-900 underline-offset-2 hover:underline dark:text-neutral-100"
                      >
                        {row.path.split("/").slice(-1)[0].replace(/\.md$/, "")}
                      </Link>
                    </td>
                    <td className="px-3.5 py-2.5">
                      <StatusPill status={row.status} />
                    </td>
                    <td className="px-3.5 py-2.5 text-neutral-500">{row.owner || "—"}</td>
                    <td className="px-3.5 py-2.5 font-mono text-xs text-neutral-500">
                      {row.updated || "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Open Tasks */}
      <section>
        <div className="mb-3 flex items-baseline justify-between">
          <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">Open Tasks</h2>
          <span className="text-xs text-neutral-400">{tasks.length}</span>
        </div>
        {tasks.length === 0 ? (
          <p className="text-sm text-neutral-400">No open tasks.</p>
        ) : phone ? (
          <PhoneRecords
            records={tasks.map((row) => ({
              key: row.path,
              to: pageHref(slug, row.path),
              title: pageName(row.path),
              badge: <StatusPill status={row.status} />,
              detail: [row.epic || "_tasks", row.priority].filter(Boolean).join(" · "),
            }))}
          />
        ) : (
          <div className="overflow-x-auto rounded-lg border border-neutral-200 dark:border-neutral-800">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-neutral-200 bg-neutral-50/70 text-[11px] font-medium tracking-wide text-neutral-500 uppercase dark:border-neutral-800 dark:bg-neutral-900/50">
                  <th className="px-3.5 py-2">Task</th>
                  <th className="px-3.5 py-2">Status</th>
                  <th className="px-3.5 py-2">Priority</th>
                  <th className="px-3.5 py-2">Epic</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-neutral-100 dark:divide-neutral-800/80">
                {tasks.map((row) => (
                  <tr key={row.path} className="hover:bg-neutral-50 dark:hover:bg-neutral-900/40">
                    <td className="px-3.5 py-2.5 font-medium">
                      <Link
                        to={pageHref(slug, row.path)}
                        className="text-neutral-900 underline-offset-2 hover:underline dark:text-neutral-100"
                      >
                        {row.path.split("/").slice(-1)[0].replace(/\.md$/, "")}
                      </Link>
                    </td>
                    <td className="px-3.5 py-2.5">
                      <StatusPill status={row.status} />
                    </td>
                    <td className="px-3.5 py-2.5 text-xs text-neutral-500">{row.priority || "—"}</td>
                    <td className="px-3.5 py-2.5 font-mono text-xs text-neutral-500">
                      {row.epic || "_tasks"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Freshness */}
      <section>
        <div className="mb-3 flex items-baseline justify-between">
          <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
            Systems &amp; Reference Freshness
          </h2>
          <span className="text-xs text-neutral-400">{freshness.length}</span>
        </div>
        {freshness.length === 0 ? (
          <p className="text-sm text-neutral-400">No source-backed system or reference pages yet.</p>
        ) : phone ? (
          <PhoneRecords
            records={freshness.map((row) => ({
              key: row.path,
              to: pageHref(slug, row.path),
              title: pageName(row.path),
              badge: <Freshness row={row} />,
              detail: `${splitPath(row.path).folder} · ${
                row.last_validated_commit ? `checked at ${row.last_validated_commit}` : "unvalidated"
              }`,
            }))}
          />
        ) : (
          <div className="overflow-x-auto rounded-lg border border-neutral-200 dark:border-neutral-800">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-neutral-200 bg-neutral-50/70 text-[11px] font-medium tracking-wide text-neutral-500 uppercase dark:border-neutral-800 dark:bg-neutral-900/50">
                  <th className="px-3.5 py-2">Page</th>
                  <th className="px-3.5 py-2">Repo</th>
                  <th className="px-3.5 py-2">Commit</th>
                  <th className="px-3.5 py-2">Updated</th>
                  <th className="px-3.5 py-2">Freshness</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-neutral-100 dark:divide-neutral-800/80">
                {freshness.map((row) => (
                  <tr key={row.path} className="hover:bg-neutral-50 dark:hover:bg-neutral-900/40">
                    <td className="px-3.5 py-2.5 font-medium">
                      <Link
                        to={pageHref(slug, row.path)}
                        className="text-neutral-900 underline-offset-2 hover:underline dark:text-neutral-100"
                      >
                        {row.path}
                      </Link>
                    </td>
                    <td className="px-3.5 py-2.5 font-mono text-xs text-neutral-500">
                      {row.source_repo || "—"}
                    </td>
                    <td className="px-3.5 py-2.5 font-mono text-xs text-neutral-500">
                      {row.last_validated_commit || "unvalidated"}
                    </td>
                    <td className="px-3.5 py-2.5 font-mono text-xs text-neutral-500">
                      {row.updated || "—"}
                    </td>
                    <td className="px-3.5 py-2.5 text-xs">
                      <Freshness row={row} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Decisions */}
      {decisions.length > 0 && (
        <section>
          <div className="mb-3 flex items-baseline justify-between">
            <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
              Recent Decisions
            </h2>
            <span className="text-xs text-neutral-400">{decisions.length}</span>
          </div>
          {phone ? (
            <PhoneRecords
              records={decisions.map((row) => ({
                key: row.path,
                to: pageHref(slug, row.path),
                title: pageName(row.path),
                badge: <StatusPill status={row.status} />,
                detail: [row.source_repo, row.created].filter(Boolean).join(" · "),
              }))}
            />
          ) : (
            <div className="overflow-x-auto rounded-lg border border-neutral-200 dark:border-neutral-800">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-neutral-200 bg-neutral-50/70 text-[11px] font-medium tracking-wide text-neutral-500 uppercase dark:border-neutral-800 dark:bg-neutral-900/50">
                    <th className="px-3.5 py-2">Decision</th>
                    <th className="px-3.5 py-2">Status</th>
                    <th className="px-3.5 py-2">Repo</th>
                    <th className="px-3.5 py-2">Created</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-100 dark:divide-neutral-800/80">
                  {decisions.map((row) => (
                    <tr key={row.path} className="hover:bg-neutral-50 dark:hover:bg-neutral-900/40">
                      <td className="px-3.5 py-2.5 font-medium">
                        <Link
                          to={pageHref(slug, row.path)}
                          className="text-neutral-900 underline-offset-2 hover:underline dark:text-neutral-100"
                        >
                          {row.path.replace(/^decisions\//, "").replace(/\.md$/, "")}
                        </Link>
                      </td>
                      <td className="px-3.5 py-2.5">
                        <StatusPill status={row.status} />
                      </td>
                      <td className="px-3.5 py-2.5 font-mono text-xs text-neutral-500">
                        {row.source_repo || "—"}
                      </td>
                      <td className="px-3.5 py-2.5 font-mono text-xs text-neutral-500">
                        {row.created || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
