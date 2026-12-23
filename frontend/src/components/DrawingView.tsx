import { useEffect, useState } from "react";
import { api, type ExcalidrawScene } from "../api";
import { ExcalidrawViewer } from "./ExcalidrawViewer";

/**
 * One drawing in the Excalidraw viewer. The canvas loads when the drawing changes, not on
 * live-reload ticks, so edits in progress are never overwritten.
 */
export function DrawingView({ slug, path }: { slug: string; path: string }) {
  const [loaded, setLoaded] = useState<{ key: string; scene: ExcalidrawScene } | null>(null);
  const [error, setError] = useState<{ key: string; message: string } | null>(null);
  const key = `${slug}:${path}`;

  useEffect(() => {
    let active = true;
    api
      .excalidraw(slug, path)
      .then((res) => {
        if (active) setLoaded({ key: `${slug}:${path}`, scene: res.scene });
      })
      .catch((err: Error) => {
        if (active) setError({ key: `${slug}:${path}`, message: err.message });
      });
    return () => {
      active = false;
    };
  }, [slug, path]);

  if (error?.key === key) {
    return (
      <div className="m-6 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
        {error.message}
      </div>
    );
  }
  if (loaded?.key !== key) {
    return (
      <div className="flex flex-1 items-center justify-center text-sm text-neutral-400">
        Loading drawing…
      </div>
    );
  }
  return <ExcalidrawViewer key={key} slug={slug} path={path} scene={loaded.scene} />;
}
