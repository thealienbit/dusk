import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { CheckCircle2, Terminal } from "lucide-react";
import { api, type AuditData, type AuditFinding } from "../api";
import { PhoneRecords } from "../components/phone/PhoneRecords";
import { PhoneSegments } from "../components/phone/PhoneSegments";
import { phoneMainButton } from "../components/phone/styles";
import { PhoneFooterActions } from "../components/shell/TopBar";
import { closeDriftPrompt } from "../state/agentPrompts";
import { usePhoneLayout } from "../state/phoneLayout";
import { useProjectHistory } from "./ProjectLayout";

function pageHref(slug: string, path: string) {
  return `/projects/${encodeURIComponent(slug)}/page/${path
    .split("/")
    .map(encodeURIComponent)
    .join("/")}`;
}

function LevelBadge({ level }: { level: AuditFinding["level"] }) {
  return (
    <span
      className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-medium uppercase ${
        level === "error"
          ? "bg-rose-50 text-rose-700 dark:bg-rose-950/50 dark:text-rose-300"
          : "bg-amber-50 text-amber-700 dark:bg-amber-950/50 dark:text-amber-300"
      }`}
    >
      {level}
    </span>
  );
}

export function AuditView() {
  const { slug = "" } = useParams();
  const phone = usePhoneLayout();
  const { askAgent } = useProjectHistory();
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
    <div className="space-y-6 phone:space-y-4">
      {phone && (
        <>
          <PhoneSegments
            label="What to check"
            options={[
              { id: "full", label: "Full audit" },
              { id: "graph", label: "Graph only" },
            ]}
            value={graphOnly ? "graph" : "full"}
            onChange={(next) => setGraphOnly(next === "graph")}
          />
          {!loading && data && !data.clean && (
            <PhoneFooterActions>
              <button
                type="button"
                onClick={() => askAgent(closeDriftPrompt(slug), "Added to the prompt")}
                className={`${phoneMainButton} min-w-0 flex-1`}
              >
                <Terminal className="h-4 w-4 shrink-0" />
                Ask agent to fix the drift
              </button>
            </PhoneFooterActions>
          )}
        </>
      )}
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-neutral-200 pb-5 phone:hidden dark:border-neutral-800">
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
          ) : phone ? (
            <PhoneRecords
              records={data.findings.map((finding, idx) => ({
                key: `${finding.page}-${idx}`,
                to: finding.page.endsWith(".md") ? pageHref(slug, finding.page) : undefined,
                title: finding.page,
                badge: <LevelBadge level={finding.level} />,
                detail: finding.message,
              }))}
            />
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
                        <LevelBadge level={finding.level} />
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
