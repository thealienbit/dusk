import { useCallback, useEffect, useMemo, useRef } from "react";
import { Excalidraw } from "@excalidraw/excalidraw";
import "@excalidraw/excalidraw/index.css";
import type { ExcalidrawScene } from "../api";

interface ExcalidrawEditorProps {
  scene: ExcalidrawScene;
  theme: "light" | "dark";
  onSceneDirty: (getSnapshot: () => ExcalidrawScene) => void;
}

function elementsSignature(elements: readonly Record<string, unknown>[]): string {
  return elements
    .map((el) => `${el.id}:${el.version ?? 0}:${el.versionNonce ?? 0}:${el.isDeleted ? 1 : 0}`)
    .join("|");
}

export default function ExcalidrawEditor({
  scene,
  theme,
  onSceneDirty,
}: ExcalidrawEditorProps) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const apiRef = useRef<any>(null);
  const lastSigRef = useRef<string>(
    elementsSignature((scene.elements || []) as unknown as Record<string, unknown>[])
  );
  const mountedRef = useRef(false);

  useEffect(() => {
    const t = setTimeout(() => {
      mountedRef.current = true;
    }, 300);
    return () => clearTimeout(t);
  }, []);

  const initialData = useMemo(() => {
    const cleanAppState = { ...(scene.appState || {}) };
    delete cleanAppState.collaborators;
    return {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      elements: (scene.elements || []) as any,
      appState: {
        ...cleanAppState,
        theme,
      },
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      files: (scene.files || {}) as any,
      scrollToContent: true,
    };
    // Initial scene only on mount (keyed by path in parent)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scene]);

  const buildSnapshot = useCallback((): ExcalidrawScene => {
    const exApi = apiRef.current;
    if (!exApi) return scene;
    const rawApp = exApi.getAppState() || {};
    return {
      type: "excalidraw",
      version: 2,
      source: scene.source || "https://excalidraw.com",
      elements: exApi.getSceneElements(),
      appState: {
        gridSize: rawApp.gridSize ?? 20,
        gridStep: rawApp.gridStep ?? 5,
        gridModeEnabled: Boolean(rawApp.gridModeEnabled),
        viewBackgroundColor: rawApp.viewBackgroundColor || "#ffffff",
      },
      files: exApi.getFiles() || {},
    };
  }, [scene]);

  const handleChange = useCallback(
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (elements: readonly any[]) => {
      const sig = elementsSignature(elements);
      if (!mountedRef.current) {
        lastSigRef.current = sig;
        return;
      }
      if (sig !== lastSigRef.current) {
        lastSigRef.current = sig;
        onSceneDirty(buildSnapshot);
      }
    },
    [onSceneDirty, buildSnapshot]
  );

  return (
    <div className="h-full w-full">
      <Excalidraw
        excalidrawAPI={(api) => {
          apiRef.current = api;
        }}
        initialData={initialData}
        theme={theme}
        onChange={handleChange}
        UIOptions={{
          canvasActions: {
            loadScene: true,
            saveToActiveFile: false,
            export: { saveFileToDisk: true },
            toggleTheme: false,
          },
        }}
      />
    </div>
  );
}
