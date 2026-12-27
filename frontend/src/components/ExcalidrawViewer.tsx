import { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { Check, Maximize2, Minimize2, Pencil, Save, Scan } from "lucide-react";
import { api, type ExcalidrawScene } from "../api";
import { usePhoneLayout } from "../state/phoneLayout";
import { useTheme } from "../theme";
import { phoneButton, phoneIconButton } from "./phone/styles";
import { PhoneHeaderActions, TopBarActions } from "./shell/TopBar";

const ExcalidrawEditor = lazy(() => import("./ExcalidrawEditor"));

interface ExcalidrawViewerProps {
  slug: string;
  path: string;
  scene: ExcalidrawScene;
}

type SaveState = "saved" | "dirty" | "saving" | "error";

export function ExcalidrawViewer({ slug, path, scene }: ExcalidrawViewerProps) {
  const { theme } = useTheme();
  const phone = usePhoneLayout();
  // On a phone a drawing opens for looking, because a finger moves the page and draws alike
  const [editing, setEditing] = useState(false);
  const viewOnly = phone && !editing;
  const fitRef = useRef<(() => void) | null>(null);
  const [fullscreen, setFullscreen] = useState(false);
  const [saveState, setSaveState] = useState<SaveState>("saved");
  const [saveError, setSaveError] = useState<string | null>(null);
  const snapshotGetterRef = useRef<(() => ExcalidrawScene) | null>(null);
  const autosaveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const canSave = path.startsWith("Excalidraw/");

  const performSave = useCallback(async () => {
    if (!canSave || !snapshotGetterRef.current) return;
    if (autosaveTimerRef.current) {
      clearTimeout(autosaveTimerRef.current);
      autosaveTimerRef.current = null;
    }
    setSaveState("saving");
    setSaveError(null);
    try {
      const latest = snapshotGetterRef.current();
      await api.saveExcalidraw(slug, path, latest);
      setSaveState("saved");
    } catch (err) {
      setSaveState("error");
      setSaveError(err instanceof Error ? err.message : "Failed to save");
    }
  }, [canSave, slug, path]);

  const handleSceneDirty = useCallback(
    (getSnapshot: () => ExcalidrawScene) => {
      snapshotGetterRef.current = getSnapshot;
      if (!canSave) return;
      setSaveState("dirty");
      if (autosaveTimerRef.current) clearTimeout(autosaveTimerRef.current);
      autosaveTimerRef.current = setTimeout(() => {
        void performSave();
      }, 1400);
    },
    [canSave, performSave]
  );

  // Clean up timer on unmount or path switch
  useEffect(() => {
    setSaveState("saved");
    setSaveError(null);
    snapshotGetterRef.current = null;
    return () => {
      if (autosaveTimerRef.current) clearTimeout(autosaveTimerRef.current);
    };
  }, [path]);

  // Cmd/Ctrl+S to save immediately, Esc to exit fullscreen
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (document.activeElement?.closest(".xterm")) return;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void performSave();
      } else if (e.key === "Escape" && fullscreen) {
        setFullscreen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [performSave, fullscreen]);

  const title = path.split("/").slice(-1)[0].replace(/\.excalidraw\.md$/, "");

  const saveStatus = (
    <span className="text-xs text-neutral-500">
      {saveState === "saving" && "Saving…"}
      {saveState === "dirty" && "Unsaved"}
      {saveState === "saved" && (
        <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400">
          <Check className="h-3 w-3" /> Saved
        </span>
      )}
      {saveState === "error" && (
        <span className="text-rose-600 dark:text-rose-400" title={saveError || undefined}>
          Save failed
        </span>
      )}
    </span>
  );

  const phoneActions =
    canSave &&
    (editing ? (
      <>
        {saveStatus}
        <button
          type="button"
          onClick={() => {
            setEditing(false);
            if (saveState === "dirty" || saveState === "error") void performSave();
          }}
          className={`${phoneButton} ml-2 px-3`}
        >
          Done
        </button>
      </>
    ) : (
      <>
        {saveState !== "saved" && saveStatus}
        <button
          type="button"
          onClick={() => setEditing(true)}
          aria-label="Edit drawing"
          className={phoneIconButton}
        >
          <Pencil className="h-5 w-5" />
        </button>
      </>
    ));

  const actions = (
    <>
      {canSave && (
        <>
          {saveStatus}

          <button
            type="button"
            onClick={() => void performSave()}
            disabled={saveState === "saving" || saveState === "saved"}
            title="Save drawing (Cmd/Ctrl+S)"
            className="inline-flex items-center gap-1.5 rounded-md border border-neutral-200 bg-white px-2.5 py-1 text-xs font-medium text-neutral-700 transition hover:bg-neutral-100 disabled:opacity-40 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
          >
            <Save className="h-3.5 w-3.5" />
            Save
          </button>
        </>
      )}

      <button
        type="button"
        onClick={() => setFullscreen((f) => !f)}
        title={fullscreen ? "Exit full screen (Esc)" : "Full screen"}
        aria-label={fullscreen ? "Exit full screen" : "Full screen"}
        className="inline-flex items-center justify-center rounded-md border border-neutral-200 bg-white p-1.5 text-neutral-600 transition hover:bg-neutral-100 hover:text-neutral-950 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:bg-neutral-800 dark:hover:text-neutral-50"
      >
        {fullscreen ? (
          <Minimize2 className="h-3.5 w-3.5" />
        ) : (
          <Maximize2 className="h-3.5 w-3.5" />
        )}
      </button>
    </>
  );

  return (
    <div
      className={
        fullscreen
          ? "fixed inset-0 z-50 flex flex-col bg-white dark:bg-[#121212]"
          : "flex h-full w-full flex-1 flex-col overflow-hidden bg-white dark:bg-[#121212]"
      }
    >
      {/* In full screen the shared top bar is covered, so the drawing brings its own */}
      {fullscreen ? (
        <div className="flex h-11 shrink-0 items-center justify-between gap-4 border-b border-neutral-200 bg-neutral-50/90 px-4 dark:border-neutral-800 dark:bg-neutral-950/90">
          <h1 className="truncate text-sm font-semibold text-neutral-950 dark:text-neutral-50">
            {title}
          </h1>
          <div className="flex shrink-0 items-center gap-2">{actions}</div>
        </div>
      ) : (
        <>
          <TopBarActions>{!phone && actions}</TopBarActions>
          <PhoneHeaderActions>{phoneActions}</PhoneHeaderActions>
        </>
      )}

      {/* Real embedded Excalidraw canvas */}
      <div
        className={`relative flex-1 overflow-hidden ${
          viewOnly ? "[&_.App-bottom-bar]:hidden!" : ""
        }`}
      >
        <Suspense
          fallback={
            <div className="flex h-full items-center justify-center text-sm text-neutral-400">
              Loading Excalidraw editor…
            </div>
          }
        >
          <ExcalidrawEditor
            key={path}
            scene={scene}
            theme={theme}
            viewOnly={viewOnly}
            fitOnOpen={phone}
            onReady={(fit) => {
              fitRef.current = fit;
            }}
            onSceneDirty={handleSceneDirty}
          />
        </Suspense>
        {viewOnly && (
          <div className="pointer-events-none absolute inset-x-0 bottom-0 z-10 flex items-center justify-between p-3 pl-4">
            <span className="text-[13px] text-neutral-500 dark:text-neutral-400">
              Pinch to zoom, drag to move
            </span>
            <button
              type="button"
              onClick={() => fitRef.current?.()}
              aria-label="Fit the drawing to the screen"
              className={`${phoneButton} pointer-events-auto w-11 px-0 shadow-md`}
            >
              <Scan className="h-5 w-5" />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
