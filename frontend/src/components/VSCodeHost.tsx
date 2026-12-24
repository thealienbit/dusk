import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { RotateCw } from "lucide-react";
import { api } from "../api";
import { dispatchDuskCommand, matchVSCodeKey, type ActivePane } from "../keybindings";
import { useCodeWorkspace } from "../state/codeWorkspace";
import { VSCodeWindows } from "../state/vscodeWindows";
import { EditorError } from "./EditorError";
import { TopBarActions } from "./shell/TopBar";

interface VSCodeHostProps {
  slug: string;
  /** False on other pages. The windows then stay loaded, but hidden. */
  visible: boolean;
  activePane: ActivePane;
  onProblem: (message: string) => void;
}

/**
 * VS Code in the Code view: one iframe for each worktree in use.
 *
 * It sits next to the page rather than in it, because an iframe that leaves the page loads again.
 */
export function VSCodeHost({ slug, visible, activePane, onProblem }: VSCodeHostProps) {
  const { selectedRepo, worktreeParam, openTick, consumePendingOpen } = useCodeWorkspace();
  const [windows] = useState(
    () =>
      new VSCodeWindows(
        {
          open: (target) => api.openVSCode(slug, target),
          close: api.closeVSCodeWindow,
          restart: api.restartVSCode,
        },
        window.location.host,
        onProblem
      )
  );
  const { frames, currentKey, restarting } = useSyncExternalStore(
    windows.subscribe,
    windows.getState
  );
  const current = frames.find((frame) => frame.key === currentKey);
  const currentRef = useRef<HTMLIFrameElement | null>(null);

  // Leaves the keyboard alone while the user types in the agent panel
  const focusEditor = useCallback(() => {
    const active = document.activeElement;
    if (active === document.body || active?.closest("main, header")) {
      currentRef.current?.contentWindow?.focus();
    }
  }, []);

  // VS Code takes the keyboard when it finishes loading. Without this, text the user is typing
  // in the agent panel or the file finder would end up in their code. A click or the Tab key may move it.
  const movedInsideAt = useRef(-Infinity);
  useEffect(() => {
    if (!visible) return;
    let lost: EventTarget | null = null;
    const onFocusOut = (e: FocusEvent) => {
      lost = e.target;
      window.setTimeout(() => (lost = null), 0);
    };
    const onBlur = () => {
      if (performance.now() - movedInsideAt.current < 300) return;
      const previous = lost;
      if (!(previous instanceof HTMLElement) || previous.closest("main, header")) return;
      // Not right here, because the browser is still moving the keyboard. A microtask runs once
      // it is done, but before the next key press.
      queueMicrotask(() => {
        if (document.activeElement instanceof HTMLIFrameElement && previous.isConnected) {
          previous.focus();
        }
      });
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Tab") movedInsideAt.current = performance.now();
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("focusout", onFocusOut);
    window.addEventListener("blur", onBlur);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("focusout", onFocusOut);
      window.removeEventListener("blur", onBlur);
    };
  }, [visible]);

  useEffect(() => {
    const onPageHide = () => windows.closeAll(true);
    window.addEventListener("pagehide", onPageHide);
    return () => {
      window.removeEventListener("pagehide", onPageHide);
      windows.closeAll();
    };
  }, [windows]);

  useEffect(() => {
    if (!visible) return;
    // Deferred so React's development double-mount doesn't open two windows
    const timer = window.setTimeout(() => {
      windows.show(selectedRepo, worktreeParam, consumePendingOpen());
      window.setTimeout(focusEditor, 0);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [visible, windows, selectedRepo, worktreeParam, openTick, consumePendingOpen, focusEditor]);

  // Follow Dusk's pane shortcuts
  useEffect(() => {
    if (!visible) return;
    if (activePane === "main") focusEditor();
    else if (document.activeElement === currentRef.current) currentRef.current?.blur();
  }, [visible, activePane, focusEditor]);

  // An iframe takes the mouse from Dusk, so drags such as resizing the agent panel would get stuck
  const [dragging, setDragging] = useState(false);
  useEffect(() => {
    if (!visible) return;
    const onDown = (e: MouseEvent) => e.isTrusted && setDragging(true);
    const onUp = () => setDragging(false);
    window.addEventListener("mousedown", onDown);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("mouseup", onUp);
      setDragging(false);
    };
  }, [visible]);

  /** Runs each time a window loads, also when it is reloaded from inside VS Code. */
  const onLoad = (id: number, iframe: HTMLIFrameElement) => {
    windows.markLoaded(id);
    const inside = iframe.contentWindow;
    if (!inside) return;
    inside.addEventListener(
      "keydown",
      (e) => {
        const command = matchVSCodeKey(e);
        if (!command) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        dispatchDuskCommand(command);
      },
      true
    );
    // Dusk's page does not see clicks in an iframe, and needs them to close its menus
    inside.addEventListener(
      "pointerdown",
      () => {
        movedInsideAt.current = performance.now();
        iframe.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
        iframe.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
      },
      true
    );
  };

  const running = Boolean(current?.loaded) && !restarting;
  const status = restarting
    ? "Restarting VS Code…"
    : current?.error
      ? "VS Code stopped"
      : running
        ? "VS Code"
        : "Starting VS Code…";

  return (
    <div
      className={visible ? "relative flex min-h-0 flex-1 flex-col bg-white dark:bg-neutral-950" : "hidden"}
    >
      {visible && (
        <TopBarActions>
          <span
            title={status}
            className="inline-flex items-center gap-1.5 text-[11px] text-neutral-500 dark:text-neutral-400"
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${running ? "bg-emerald-500" : "bg-neutral-400"}`}
            />
            <span className="hidden lg:inline">{status}</span>
          </span>
          <button
            type="button"
            onClick={() => void windows.restart()}
            disabled={restarting}
            title="Restart VS Code"
            aria-label="Restart VS Code"
            className="inline-flex h-6 items-center gap-1 rounded-md border border-neutral-200 bg-white px-2 text-[11px] font-medium text-neutral-600 transition hover:border-neutral-300 hover:text-neutral-900 disabled:opacity-50 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:border-neutral-700 dark:hover:text-neutral-100"
          >
            <RotateCw className="h-3 w-3" />
            <span className="hidden lg:inline">Restart</span>
          </button>
        </TopBarActions>
      )}

      {current?.error && !restarting ? (
        <EditorError
          title="Could not start VS Code"
          message={current.error}
          onRetry={() => windows.retry()}
        />
      ) : (
        (restarting || !current?.src) && (
          <div className="flex flex-1 items-center justify-center text-xs text-neutral-400">
            {status}
          </div>
        )
      )}

      {frames.map(
        (frame) =>
          frame.src && (
            <iframe
              key={frame.id}
              ref={frame.key === currentKey ? currentRef : undefined}
              src={frame.src}
              title={`VS Code: ${frame.repo}`}
              onLoad={(e) => onLoad(frame.id, e.currentTarget)}
              className={`min-h-0 w-full flex-1 border-0 ${dragging ? "pointer-events-none" : ""} ${
                frame.key === currentKey && !restarting ? "" : "hidden"
              }`}
            />
          )
      )}
    </div>
  );
}
