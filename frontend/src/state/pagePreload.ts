import { useEffect, useMemo } from "react";
import { pageCache } from "./pageCache";

const HOVER_DELAY_MS = 100;

/** Preloads a docs page once the pointer rests on its link. Pass null when it leaves. */
export function usePagePreload(slug: string): { hover: (path: string | null) => void } {
  const preload = useMemo(() => {
    let timer: number | undefined;
    let current: string | null = null;
    return {
      hover(path: string | null) {
        if (path === current) return;
        current = path;
        window.clearTimeout(timer);
        if (path) timer = window.setTimeout(() => pageCache.preload(slug, path), HOVER_DELAY_MS);
      },
    };
  }, [slug]);

  useEffect(() => () => preload.hover(null), [preload]);
  return preload;
}
