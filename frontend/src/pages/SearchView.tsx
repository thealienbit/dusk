import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, type SearchData } from "../api";
import { PhoneSearch } from "../components/phone/PhoneSearch";
import { usePhoneLayout } from "../state/phoneLayout";

function pageHref(slug: string, path: string) {
  return `/projects/${encodeURIComponent(slug)}/page/${path
    .split("/")
    .map(encodeURIComponent)
    .join("/")}`;
}

export function SearchView() {
  const { slug = "" } = useParams();
  const [params] = useSearchParams();
  const q = params.get("q") || "";
  const phone = usePhoneLayout();

  const [data, setData] = useState<SearchData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!q.trim()) {
      setData({ hits: [], total: 0 });
      return;
    }
    let active = true;
    setData(null);
    setError(null);
    api
      .search(slug, q)
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [slug, q]);

  if (phone) {
    return (
      <PhoneSearch
        key={q}
        query={q}
        data={data}
        error={error}
        hrefFor={(path) => pageHref(slug, path)}
      />
    );
  }

  return (
    <div className="space-y-6">
      <header className="border-b border-neutral-200 pb-5 dark:border-neutral-800">
        <h1 className="text-xl font-semibold tracking-tight text-neutral-950 dark:text-neutral-50">
          Search: "{q}"
        </h1>
        {data && (
          <p className="mt-1 text-sm text-neutral-500">
            {data.total} matching {data.total === 1 ? "page" : "pages"}
          </p>
        )}
      </header>

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
          {error}
        </div>
      )}

      {!data && !error && <p className="text-sm text-neutral-400">Searching…</p>}

      {data && data.hits.length === 0 && (
        <p className="text-sm text-neutral-500">No pages matched "{q}".</p>
      )}

      {data && data.hits.length > 0 && (
        <div className="divide-y divide-neutral-200 rounded-lg border border-neutral-200 dark:divide-neutral-800 dark:border-neutral-800">
          {data.hits.map((hit) => (
            <div key={hit.path} className="p-4">
              <div className="flex items-center justify-between gap-2">
                <Link
                  to={pageHref(slug, hit.path)}
                  className="font-mono text-sm font-medium text-neutral-950 underline-offset-2 hover:underline dark:text-neutral-50"
                >
                  {hit.path}
                </Link>
                {hit.type && (
                  <span className="rounded bg-neutral-100 px-1.5 py-0.5 text-[11px] text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400">
                    {hit.type}
                  </span>
                )}
              </div>
              {hit.lines.length > 0 && (
                <div className="mt-2 space-y-1">
                  {hit.lines.map((ln, idx) => (
                    <div
                      key={`${ln.line}-${idx}`}
                      className="truncate font-mono text-xs text-neutral-500 dark:text-neutral-400"
                    >
                      <span className="mr-2 text-neutral-400">L{ln.line}</span>
                      {ln.snippet}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
