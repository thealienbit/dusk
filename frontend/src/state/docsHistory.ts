import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useNavigationType } from "react-router-dom";
import { api, type DocsState } from "../api";

/** Each stack keeps this many pages, as the server does. */
const HISTORY_LIMIT = 50;
const SAVE_DELAY_MS = 300;

interface History extends DocsState {
  slug: string;
}

export function pageHref(slug: string, page: string): string {
  return `/projects/${encodeURIComponent(slug)}/page/${page.split("/").map(encodeURIComponent).join("/")}`;
}

/**
 * Docs back and forward for one project, kept on the server so they survive a reload.
 *
 * Opening a page pushes the current one onto back and clears forward. Back and forward move
 * one page between the stacks, the way browsers and editors do; the browser's own Back and
 * Forward buttons count as the same when they land on the next page in a stack.
 */
export function useDocsHistory(slug: string, activePagePath: string | null) {
  const navigate = useNavigate();
  const navigationType = useNavigationType();
  const [history, setHistory] = useState<History | null>(null);
  const loaded = history !== null && history.slug === slug;
  // The page Dusk's own Back or Forward is moving to, so it isn't taken as a new page.
  const movingRef = useRef<{ slug: string; target: string; direction: "back" | "forward" } | null>(
    null
  );
  const activeRef = useRef(activePagePath);
  activeRef.current = activePagePath;

  // Load the project's history. A page opened meanwhile (the URL) counts as a new page.
  useEffect(() => {
    if (!slug) return;
    let active = true;
    movingRef.current = null;
    api
      .docsState(slug)
      .catch((): DocsState => ({ current_page: null, back: [], forward: [] }))
      .then((saved) => {
        if (!active) return;
        const here = activeRef.current;
        if (here && saved.current_page && here !== saved.current_page) {
          setHistory({
            slug,
            current_page: here,
            back: [saved.current_page, ...saved.back].slice(0, HISTORY_LIMIT),
            forward: [],
          });
        } else {
          setHistory({ slug, ...saved, current_page: here ?? saved.current_page });
        }
      });
    return () => {
      active = false;
    };
  }, [slug]);

  // Follow the page shown. Worked out here, not in a state updater, because updaters may
  // run twice and the page Dusk is moving to must be used once.
  useEffect(() => {
    if (!loaded || !activePagePath || history.current_page === activePagePath) return;
    const moving = movingRef.current;
    movingRef.current = null;
    const pop = navigationType === "POP";
    const direction =
      moving && moving.slug === slug && moving.target === activePagePath
        ? moving.direction
        : pop && history.back[0] === activePagePath
          ? "back"
          : pop && history.forward[0] === activePagePath
            ? "forward"
            : null;
    const current = history.current_page;
    const pushed = (stack: string[]) => (current ? [current, ...stack] : stack).slice(0, HISTORY_LIMIT);
    setHistory(
      direction === "back"
        ? { slug, current_page: activePagePath, back: history.back.slice(1), forward: pushed(history.forward) }
        : direction === "forward"
          ? { slug, current_page: activePagePath, back: pushed(history.back), forward: history.forward.slice(1) }
          : { slug, current_page: activePagePath, back: pushed(history.back), forward: [] }
    );
  }, [loaded, history, slug, activePagePath, navigationType]);

  // Save shortly after a change, and right away when the page is hidden or closed
  const pendingRef = useRef<History | null>(null);
  const flush = useCallback((keepalive = false) => {
    const pending = pendingRef.current;
    if (!pending) return;
    pendingRef.current = null;
    const { slug: target, ...state } = pending;
    api.saveDocsState(target, state, keepalive).catch(() => {
      // the next change saves again
    });
  }, []);
  const lastSavedRef = useRef<string>("");
  useEffect(() => {
    if (!history) return;
    const body = JSON.stringify(history);
    if (body === lastSavedRef.current) return;
    lastSavedRef.current = body;
    pendingRef.current = history;
    const timer = window.setTimeout(() => flush(), SAVE_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [history, flush]);
  useEffect(() => {
    const onHidden = () => {
      if (document.visibilityState === "hidden") flush(true);
    };
    const onHide = () => flush(true);
    document.addEventListener("visibilitychange", onHidden);
    window.addEventListener("pagehide", onHide);
    return () => {
      document.removeEventListener("visibilitychange", onHidden);
      window.removeEventListener("pagehide", onHide);
      flush();
    };
  }, [flush]);

  const go = useCallback(
    (direction: "back" | "forward") => {
      if (!loaded || !history) return;
      const target = direction === "back" ? history.back[0] : history.forward[0];
      if (!target) return;
      movingRef.current = { slug, target, direction };
      navigate(pageHref(slug, target));
    },
    [loaded, history, slug, navigate]
  );
  const goBack = useCallback(() => go("back"), [go]);
  const goForward = useCallback(() => go("forward"), [go]);

  return {
    /** The page Docs shows, or showed last; null before anything was opened. */
    currentPage: loaded ? history.current_page : null,
    previousPage: loaded ? history.back[0] ?? null : null,
    nextPage: loaded ? history.forward[0] ?? null : null,
    goBack,
    goForward,
  };
}
