import { useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { api, ApiError, type ExcalidrawScene, type PageData } from "../api";
import { ExcalidrawViewer } from "../components/ExcalidrawViewer";
import { MarkdownView } from "../components/MarkdownView";
import { PageInfo } from "../components/PageInfo";
import { TopBarLocation } from "../components/shell/TopBar";
import { pageCache } from "../state/pageCache";
import { useProjectHistory } from "./ProjectLayout";

function pageHref(slug: string, path: string) {
  return `/projects/${encodeURIComponent(slug)}/page/${path
    .split("/")
    .map(encodeURIComponent)
    .join("/")}`;
}

export function PageView() {
  const { slug = "", "*": rawPath = "" } = useParams();
  const path = decodeURIComponent(rawPath);
  const { refreshTick } = useProjectHistory();

  const [page, setPage] = useState<PageData | null>(null);
  const [scene, setScene] = useState<ExcalidrawScene | null>(null);
  const [error, setError] = useState<string | null>(null);
  const loadedExcalidrawPathRef = useRef<string | null>(null);

  useEffect(() => {
    let active = true;
    setError(null);
    const isNewTarget = loadedExcalidrawPathRef.current !== `${slug}:${path}`;

    // Show the last copy at once, then replace it with the current page
    const cached = pageCache.peek(slug, path);
    if (cached) setPage(cached);

    pageCache
      .load(slug, path)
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
        // A failed refresh keeps the cached page on screen, unless the server refused the page
        if (active && (!cached || err instanceof ApiError)) setError(err.message);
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

  if (page.is_excalidraw) {
    if (!scene) {
      return (
        <div className="flex flex-1 items-center justify-center text-sm text-neutral-400">
          Loading drawing…
        </div>
      );
    }
    return <ExcalidrawViewer slug={slug} path={page.path} scene={scene} />;
  }

  return (
    <>
      <TopBarLocation>
        <PageInfo key={page.path} page={page} hrefFor={(target) => pageHref(slug, target)} />
      </TopBarLocation>
      <article className="mx-auto max-w-[800px] min-w-0">
        <MarkdownView slug={slug} content={page.content || ""} linkMap={page.link_map || {}} />
      </article>
    </>
  );
}
