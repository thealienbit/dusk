import { Suspense, lazy, useEffect, useLayoutEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { ApiError, type EditableText } from "../api";
import { usePhoneDialogArea } from "../state/phoneLayout";
import { touchButton } from "./phone/styles";

const CodeMirrorEditor = lazy(() => import("./CodeMirrorEditor"));

const plainButton =
  `rounded-md border border-neutral-200 px-3 py-1.5 text-xs text-neutral-600 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-800 dark:text-neutral-300 dark:hover:bg-neutral-800 ${touchButton}`;
const dangerButton =
  `rounded-md bg-rose-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-rose-700 disabled:opacity-50 ${touchButton}`;

/** CodeMirror turns every line ending into \n, so do the same before comparing. */
const asEdited = (content: string) => content.replace(/\r\n?/g, "\n");

interface FileEditorDialogProps {
  file: EditableText;
  language: string;
  note: string;
  /** Rejects with an `ApiError` of status 409 if the file changed since it was read. */
  onSave: (content: string, baseHash: string) => Promise<void>;
  onReload: () => Promise<EditableText>;
  onClose: () => void;
}

/** Edits one text file. It never closes or reloads over unsaved changes without asking. */
export function FileEditorDialog({
  file,
  language,
  note,
  onSave,
  onReload,
  onClose,
}: FileEditorDialogProps) {
  const [loaded, setLoaded] = useState({ file, version: 0 });
  const [text, setText] = useState(() => asEdited(file.content));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const keepRef = useRef<HTMLButtonElement | null>(null);
  const phoneArea = usePhoneDialogArea();

  const dirty = text !== asEdited(loaded.file.content);

  // Before the editor's own effect: a dialog moves the focus when it opens, and the editor must
  // take it after that
  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  useEffect(() => {
    if (leaving) keepRef.current?.focus();
  }, [leaving]);

  // Closing or reloading the browser tab
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const requestClose = () => {
    if (busy) return;
    if (dirty) setLeaving(true);
    else onClose();
  };

  const keepEditing = () => {
    setLeaving(false);
    dialogRef.current?.querySelector<HTMLElement>(".cm-content")?.focus();
  };

  const save = async () => {
    if (busy || !dirty) return;
    setBusy(true);
    setError(null);
    setStale(false);
    try {
      await onSave(text, loaded.file.hash);
      onClose();
    } catch (err) {
      setError((err as Error).message);
      setStale(err instanceof ApiError && err.status === 409);
      setBusy(false);
    }
  };

  const reload = async () => {
    setBusy(true);
    try {
      const fresh = await onReload();
      setLoaded((current) => ({ file: fresh, version: current.version + 1 }));
      setText(asEdited(fresh.content));
      setError(null);
      setStale(false);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <dialog
      ref={dialogRef}
      style={phoneArea}
      aria-labelledby="file-editor-title"
      onCancel={(e) => {
        e.preventDefault();
        requestClose();
      }}
      onKeyDown={(e) => {
        e.stopPropagation(); // keep Dusk's single-key shortcuts from firing behind it
        // The browser closes a dialog on a second Escape whatever `onCancel` says, so handle it here.
        // CodeMirror has already used the key if it closed its search bar.
        if (e.key === "Escape" && !e.defaultPrevented) {
          e.preventDefault();
          if (leaving) keepEditing();
          else requestClose();
        }
      }}
      className="m-auto w-full max-w-4xl rounded-xl border border-neutral-200 bg-white p-0 text-neutral-900 shadow-2xl backdrop:bg-black/55 phone:m-0 phone:h-dvh phone:max-h-none phone:max-w-none phone:flex-col phone:rounded-none phone:border-0 phone:open:flex dark:border-neutral-800 dark:bg-neutral-950 dark:text-neutral-100"
    >
      <div className="flex items-center justify-between gap-3 border-b border-neutral-200 px-4 py-3 dark:border-neutral-800">
        <div className="min-w-0">
          <h3 id="file-editor-title" className="font-mono text-xs font-semibold phone:text-[15px]">
            {file.name}
            {dirty && <span className="ml-2 font-sans font-normal text-amber-700 dark:text-amber-400">unsaved</span>}
          </h3>
          <p title={file.path} className="truncate font-mono text-[10.5px] text-neutral-500">
            {file.path}
          </p>
        </div>
        <button
          type="button"
          onClick={requestClose}
          aria-label="Close"
          className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-neutral-400 hover:bg-neutral-100 hover:text-neutral-800 phone:h-11 phone:w-11 dark:hover:bg-neutral-800"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="h-[60vh] phone:h-auto phone:min-h-0 phone:flex-1">
        <Suspense fallback={<p className="p-4 text-xs text-neutral-500">Loading the editor…</p>}>
          <CodeMirrorEditor
            key={loaded.version}
            initialText={loaded.file.content}
            language={language}
            label={`${file.name} contents`}
            onChange={setText}
            onSave={() => void save()}
          />
        </Suspense>
      </div>

      {error && (
        <div
          role="alert"
          className="max-h-40 overflow-y-auto border-t border-rose-200 bg-rose-50 px-4 py-2.5 text-xs whitespace-pre-line text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300"
        >
          {error}
          {stale && "\nCopy anything you want to keep before you load the new version."}
        </div>
      )}

      <div className="flex items-center justify-end gap-2 border-t border-neutral-200 px-4 py-2.5 phone:flex-wrap phone:px-3 dark:border-neutral-800">
        {leaving ? (
          <>
            <p className="mr-auto text-xs font-medium phone:basis-full phone:text-sm">Close without saving your changes?</p>
            <button type="button" ref={keepRef} onClick={keepEditing} className={plainButton}>
              Keep editing
            </button>
            <button type="button" onClick={onClose} className={dangerButton}>
              Discard changes
            </button>
          </>
        ) : (
          <>
            <p className="mr-auto text-xs text-neutral-500 phone:basis-full">{note}</p>
            {stale && (
              <button type="button" disabled={busy} onClick={() => void reload()} className={dangerButton}>
                Discard mine and load the new version
              </button>
            )}
            <button type="button" disabled={busy} onClick={requestClose} className={plainButton}>
              Cancel
            </button>
            <button
              type="button"
              disabled={busy || !dirty}
              onClick={() => void save()}
              className={`rounded-md bg-neutral-900 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-neutral-800 disabled:opacity-50 dark:bg-solid dark:text-neutral-950 ${touchButton}`}
            >
              {busy ? "Saving…" : "Save"}
            </button>
          </>
        )}
      </div>
    </dialog>
  );
}
