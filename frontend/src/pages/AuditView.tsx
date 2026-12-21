import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { CheckCircle2 } from "lucide-react";
import { api, type AuditData } from "../api";

function pageHref(slug: string, path: string) {
  return `/projects/${encodeURIComponent(slug)}/page/${path
    .split("/")
    .map(encodeURIComponent)
    .join("/")}`;
}

export function AuditView() {
  const { slug = "" } = useParams();
  const [graphOnly, setGraphOnly] = useState(false);
  const [data, setData] = useState<AuditData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    api
      .audit(slug, graphOnly)
      .then((res) => {
        if (active) setData(res);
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
  }, [slug, graphOnly]);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-neutral-200 pb-5 dark:border-neutral-800">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-neutral-950 dark:text-neutral-50">
            Audit &amp; Drift
          </h1>
          <p className="mt-1 text-sm text-neutral-500">
            Graph reachability, root allowlist, TTL freshness, source diffs, and assertions.
          </p>
        </div>

        <div className="inline-flex rounded-lg border border-neutral-200 bg-neutral-100/70 p-0.5 text-xs dark:border-neutral-800 dark:bg-neutral-900">
          <button
            type="button"
            onClick={() => setGraphOnly(false)}
            className={`rounded-md px-3 py-1.5 font-medium transition ${
              !graphOnly
                ? "bg-white text-neutral-950 shadow-2xs dark:bg-neutral-800 dark:text-neutral-50"
                : "text-neutral-500 hover:text-neutral-800 dark:text-neutral-400"
            }`}
          >
            Full Audit
          </button>
          <button
            type="button"
            onClick={() => setGraphOnly(true)}
            className={`rounded-md px-3 py-1.5 font-medium transition ${
              graphOnly
                ? "bg-white text-neutral-950 shadow-2xs dark:bg-neutral-800 dark:text-neutral-50"
                : "text-neutral-500 hover:text-neutral-800 dark:text-neutral-400"
            }`}
          >
            Graph Only
          </button>
        </div>
      </header>

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
          {error}
        </div>
      )}

      {loading && <p className="text-sm text-neutral-400">Running audit…</p>}

      {!loading && data && (
        <>
          <div className="flex items-center gap-6 text-sm">
            <div>
              <span className="text-neutral-400">Errors: </span>
              <span
                className={`font-semibold ${
                  data.error_count > 0 ? "text-rose-600 dark:text-rose-400" : "text-neutral-900 dark:text-neutral-100"
                }`}
              >
                {data.error_count}
              </span>
            </div>
            <div>
              <span className="text-neutral-400">Drift: </span>
              <span
                className={`font-semibold ${
                  data.drift_count > 0 ? "text-amber-600 dark:text-amber-400" : "text-neutral-900 dark:text-neutral-100"
                }`}
              >
                {data.drift_count}
              </span>
            </div>
          </div>

          {data.clean ? (
            <div className="flex items-center gap-2.5 rounded-xl border border-emerald-200/80 bg-emerald-50/60 px-4 py-4 text-sm text-emerald-800 dark:border-emerald-900/50 dark:bg-emerald-950/20 dark:text-emerald-300">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              No findings — documentation is clean.
            </div>
          ) : (
            <div className="overflow-x-auto rounded-lg border border-neutral-200 dark:border-neutral-800">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-neutral-200 bg-neutral-50/70 text-[11px] font-medium tracking-wide text-neutral-500 uppercase dark:border-neutral-800 dark:bg-neutral-900/50">
                    <th className="px-3.5 py-2">Level</th>
                    <th className="px-3.5 py-2">Page</th>
                    <th className="px-3.5 py-2">Message</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-100 dark:divide-neutral-800/80">
                  {data.findings.map((finding, idx) => (
                    <tr key={`${finding.page}-${idx}`} className="hover:bg-neutral-50 dark:hover:bg-neutral-900/40">
                      <td className="px-3.5 py-2.5">
                        <span
                          className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-medium uppercase ${
                            finding.level === "error"
                              ? "bg-rose-50 text-rose-700 dark:bg-rose-950/50 dark:text-rose-300"
                              : "bg-amber-50 text-amber-700 dark:bg-amber-950/50 dark:text-amber-300"
                          }`}
                        >
                          {finding.level}
                        </span>
                      </td>
                      <td className="px-3.5 py-2.5 font-mono text-xs">
                        {finding.page.endsWith(".md") ? (
                          <Link
                            to={pageHref(slug, finding.page)}
                            className="text-neutral-900 underline-offset-2 hover:underline dark:text-neutral-100"
                          >
                            {finding.page}
                          </Link>
                        ) : (
                          <span>{finding.page}</span>
                        )}
                      </td>
                      <td className="px-3.5 py-2.5 text-neutral-700 dark:text-neutral-300">
                        {finding.message}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
