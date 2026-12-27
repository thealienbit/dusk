import { useEffect, useState } from "react";
import { Navigate, useParams } from "react-router-dom";
import { ApiError, type PageData } from "../api";
import { MarkdownView } from "../components/MarkdownView";
import { PageInfo } from "../components/PageInfo";
import { PhoneAskButton } from "../components/phone/PhoneAskButton";
import { PhonePageInfo } from "../components/phone/PhonePageInfo";
import { PhoneHeaderActions, TopBarLocation } from "../components/shell/TopBar";
import { diagramsHref, isDrawingPath } from "../state/drawings";
import { pageCache } from "../state/pageCache";
import { usePhoneLayout } from "../state/phoneLayout";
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
  // Drawings belong to Diagrams mode, however they were opened (the Docs tree, a link)
  if (isDrawingPath(path)) return <Navigate to={diagramsHref(slug, path)} replace />;
  return <DocPage slug={slug} path={path} />;
}

function DocPage({ slug, path }: { slug: string; path: string }) {
  const { refreshTick } = useProjectHistory();
  const phone = usePhoneLayout();

  const [page, setPage] = useState<PageData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setError(null);

    // Show the last copy at once, then replace it with the current page
    const cached = pageCache.peek(slug, path);
    if (cached) setPage(cached);

    pageCache
      .load(slug, path)
      .then((res) => {
        if (!active) return;
        setPage(res);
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

  const hrefFor = (target: string) => pageHref(slug, target);
  return (
    <>
      {phone ? (
        <PhoneHeaderActions>
          <PhoneAskButton path={page.path} label="Ask agent about this page" />
          <PhonePageInfo key={page.path} page={page} hrefFor={hrefFor} />
        </PhoneHeaderActions>
      ) : (
        <TopBarLocation>
          <PageInfo key={page.path} page={page} hrefFor={hrefFor} />
        </TopBarLocation>
      )}
      <article className="mx-auto max-w-[800px] min-w-0">
        <MarkdownView slug={slug} content={page.content || ""} linkMap={page.link_map || {}} />
      </article>
    </>
  );
}
