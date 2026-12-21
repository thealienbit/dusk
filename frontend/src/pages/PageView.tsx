import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { api, type ExcalidrawScene, type PageData } from "../api";
import { ExcalidrawViewer } from "../components/ExcalidrawViewer";
import { MarkdownView } from "../components/MarkdownView";
import { useProjectHistory } from "./ProjectLayout";

function shortFileName(path: string) {
  return path
    .split("/")
    .slice(-1)[0]
    .replace(/\.excalidraw\.md$/, "")
    .replace(/\.md$/, "");
}

function pageHref(slug: string, path: string) {
  return `/projects/${encodeURIComponent(slug)}/page/${path
    .split("/")
    .map(encodeURIComponent)
    .join("/")}`;
}

export function PageView() {
  const { slug = "", "*": rawPath = "" } = useParams();
  const path = decodeURIComponent(rawPath);
  const { previousPage, goToPreviousPage, refreshTick } = useProjectHistory();

  const [page, setPage] = useState<PageData | null>(null);
  const [scene, setScene] = useState<ExcalidrawScene | null>(null);
  const [error, setError] = useState<string | null>(null);
  const loadedExcalidrawPathRef = useRef<string | null>(null);

  useEffect(() => {
    let active = true;
    setError(null);
    const isNewTarget = loadedExcalidrawPathRef.current !== `${slug}:${path}`;

    api
      .page(slug, path)
      .then(async (res) => {
        if (!active) return;
        setPage(res);
        if (res.is_excalidraw) {
          // Only reload the Excalidraw canvas when switching files, not during live-reload ticks
          // so user edits in progress on the canvas are never overwritten.
          if (isNewTarget) {
            setScene(null);
            const ex = await api.excalidraw(slug, res.path);
            if (active) {
              loadedExcalidrawPathRef.current = `${slug}:${path}`;
              setScene(ex.scene);
            }
          }
        } else {
          loadedExcalidrawPathRef.current = null;
        }
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });

    return () => {
      active = false;
    };
  }, [slug, path, refreshTick]);

  if (error) {
    return (
      <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
        {error}
      </div>
    );
  }

  if (!page) {
    return <p className="text-sm text-neutral-400">Loading…</p>;
  }

  const backButton = previousPage ? (
    <button
      type="button"
      onClick={goToPreviousPage}
      title={`Back to ${previousPage}`}
      className="inline-flex items-center gap-1.5 rounded-md border border-neutral-200 bg-white px-2.5 py-1 text-xs font-medium text-neutral-600 transition hover:border-neutral-300 hover:text-neutral-950 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:border-neutral-700 dark:hover:text-neutral-50"
    >
      <ArrowLeft className="h-3.5 w-3.5 shrink-0" />
      <span className="max-w-[200px] truncate">{shortFileName(previousPage)}</span>
    </button>
  ) : null;

  if (page.is_excalidraw) {
    if (!scene) {
      return (
        <div className="flex flex-1 items-center justify-center text-sm text-neutral-400">
          Loading drawing…
        </div>
      );
    }
    return <ExcalidrawViewer slug={slug} path={page.path} scene={scene} backButton={backButton} />;
  }

  const fmEntries = Object.entries(page.frontmatter || {}).filter(
    ([, v]) => v !== "" && v !== null && !(Array.isArray(v) && v.length === 0)
  );

  return (
    <div className="grid grid-cols-1 gap-10 lg:grid-cols-[minmax(0,1fr)_220px]">
      <article className="min-w-0 max-w-[72ch]">
        <div className="mb-4 flex flex-wrap items-center gap-3">
          {backButton}
          <span className="font-mono text-xs text-neutral-400">{page.path}</span>
        </div>
        <MarkdownView slug={slug} content={page.content || ""} linkMap={page.link_map || {}} />
      </article>

      <aside className="space-y-6 border-t border-neutral-200 pt-6 text-xs lg:sticky lg:top-8 lg:self-start lg:border-t-0 lg:border-l lg:pt-0 lg:pl-6 dark:border-neutral-800">
        {fmEntries.length > 0 && (
          <div>
            <h3 className="mb-2 text-[11px] font-medium tracking-wider text-neutral-400 uppercase">
              Metadata
            </h3>
            <dl className="space-y-1.5">
              {fmEntries.map(([key, value]) => (
                <div key={key} className="flex items-baseline justify-between gap-3">
                  <dt className="shrink-0 text-neutral-500">{key}</dt>
                  <dd className="truncate font-mono text-[11px] text-neutral-800 dark:text-neutral-200">
                    {Array.isArray(value) ? value.join(", ") : String(value)}
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        )}

        <div>
          <h3 className="mb-2 text-[11px] font-medium tracking-wider text-neutral-400 uppercase">
            Outgoing Links ({page.links.length})
          </h3>
          {page.links.length === 0 ? (
            <p className="text-neutral-400">None</p>
          ) : (
            <ul className="space-y-1">
              {page.links.map((target) => (
                <li key={target}>
                  <Link
                    to={pageHref(slug, target)}
                    className="block truncate text-neutral-700 hover:text-neutral-950 hover:underline dark:text-neutral-300 dark:hover:text-neutral-50"
                  >
                    {target}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div>
          <h3 className="mb-2 text-[11px] font-medium tracking-wider text-neutral-400 uppercase">
            Backlinks ({page.backlinks.length})
          </h3>
          {page.backlinks.length === 0 ? (
            <p className="text-neutral-400">None</p>
          ) : (
            <ul className="space-y-1">
              {page.backlinks.map((src) => (
                <li key={src}>
                  <Link
                    to={pageHref(slug, src)}
                    className="block truncate text-neutral-700 hover:text-neutral-950 hover:underline dark:text-neutral-300 dark:hover:text-neutral-50"
                  >
                    {src}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>

        {page.unresolved_links.length > 0 && (
          <div>
            <h3 className="mb-2 text-[11px] font-medium tracking-wider text-rose-500 uppercase">
              Unresolved ({page.unresolved_links.length})
            </h3>
            <ul className="space-y-1 font-mono text-[11px] text-rose-600 dark:text-rose-400">
              {page.unresolved_links.map((target, idx) => (
                <li key={`${target}-${idx}`}>[[{target}]]</li>
              ))}
            </ul>
          </div>
        )}
      </aside>
    </div>
  );
}
