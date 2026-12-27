import { useEffect, useRef } from "react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { WebLinksAddon } from "@xterm/addon-web-links";
import "@xterm/xterm/css/xterm.css";
import { dispatchDuskCommand, matchTerminalEscapeKey } from "../keybindings";
import { useSettings } from "../settings";
import { TERMINAL_THEMES, oscColor } from "../state/terminalThemes";
import { attachTouchScroll } from "../state/terminalTouch";
import { useTheme } from "../theme";

/** "unknown": the connection dropped before the server confirmed, so it may have been sent. */
export type SubmitResult = "sent" | "failed" | "unknown";

export interface XtermHandle {
  /** Send text and move keyboard focus to the terminal. */
  sendText: (text: string) => void;
  /** Send raw keys without moving focus. */
  sendKeys: (data: string) => void;
  /** Have the server type a whole prompt and press Enter, without moving focus. */
  submitPrompt: (text: string) => Promise<SubmitResult>;
  /** Whether the program asked for application cursor keys, which changes what arrows send. */
  applicationCursorKeys: () => boolean;
  focus: () => void;
  fit: () => void;
}

interface XtermPaneProps {
  slug: string;
  sessionId: string;
  /** Take keyboard focus once connected. */
  autoFocus?: boolean;
  /** Whether focusing the terminal opens the on-screen keyboard. */
  softKeyboard?: boolean;
  /** Keeps the text of a small screen from growing past this size. */
  maxFontSize?: number;
  onConnectionChange?: (connected: boolean) => void;
  onExit?: (exitCode: number | null) => void;
  onReady?: (handle: XtermHandle | null) => void;
}

export function XtermPane({
  slug,
  sessionId,
  autoFocus = true,
  softKeyboard = true,
  maxFontSize,
  onConnectionChange,
  onExit,
  onReady,
}: XtermPaneProps) {
  const { settings } = useSettings();
  const { themeName } = useTheme();
  const fontFamily = settings.editor.terminal_font_family;
  const fontSize = Math.min(settings.editor.terminal_font_size || 13, maxFontSize ?? Infinity);

  const containerRef = useRef<HTMLDivElement | null>(null);
  const termRef = useRef<Terminal | null>(null);
  const fitFnRef = useRef<(() => void) | null>(null);
  const themeRef = useRef(themeName);
  const fontFamilyRef = useRef(fontFamily);
  const fontSizeRef = useRef(fontSize);
  const autoFocusRef = useRef(autoFocus);
  const onConnectionChangeRef = useRef(onConnectionChange);
  const onExitRef = useRef(onExit);
  const onReadyRef = useRef(onReady);
  themeRef.current = themeName;
  fontFamilyRef.current = fontFamily;
  fontSizeRef.current = fontSize;
  autoFocusRef.current = autoFocus;
  onConnectionChangeRef.current = onConnectionChange;
  onExitRef.current = onExit;
  onReadyRef.current = onReady;

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const term = new Terminal({
      cursorBlink: true,
      fontSize: fontSizeRef.current,
      lineHeight: 1.35,
      fontWeight: "400",
      fontWeightBold: "600",
      drawBoldTextInBrightColors: false,
      fontFamily:
        fontFamilyRef.current ||
        '"JetBrains Mono", "JetBrainsMono Nerd Font", "AdwaitaMono Nerd Font", "SF Mono", Menlo, Monaco, Consolas, monospace',
      scrollback: 5000,
      convertEol: false,
      macOptionClickForcesSelection: true,
      theme: TERMINAL_THEMES[themeRef.current],
    });
    const fitAddon = new FitAddon();
    // The addon's own handler opens a blank tab and then points it at the link. The desktop app
    // sends links to the browser, so it needs the address up front.
    const linksAddon = new WebLinksAddon((_event, uri) => {
      window.open(uri, "_blank", "noopener");
    });
    term.loadAddon(fitAddon);
    term.loadAddon(linksAddon);
    term.open(container);
    termRef.current = term;
    const detachTouchScroll = attachTouchScroll(container, term);

    // Allow Cmd/Ctrl+J and Alt+h/l/z/n/1..9 escape-hatch shortcuts to control Dusk
    // panes & tabs cleanly while keeping Ctrl+b, Esc, and all other CLI keys untouched.
    term.attachCustomKeyEventHandler((ev) => {
      if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "j") {
        return false;
      }
      if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "k" && ev.type === "keydown") {
        term.clear();
        return false;
      }
      // Cmd+\ toggles Dusk's side panel; Ctrl+\ still goes to the program (Neovim uses it)
      if (ev.metaKey && ev.key === "\\") {
        return false;
      }
      const escapeCmd = matchTerminalEscapeKey(ev);
      if (escapeCmd) {
        ev.preventDefault();
        ev.stopPropagation();
        if (ev.type === "keydown") {
          dispatchDuskCommand(escapeCmd);
        }
        return false;
      }
      if (ev.key === "Escape" || (ev.ctrlKey && ev.key === "[")) {
        ev.preventDefault();
        ev.stopPropagation();
        return true;
      }
      return true;
    });

    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${proto}//${window.location.host}/api/projects/${encodeURIComponent(
      slug
    )}/terminals/${encodeURIComponent(sessionId)}/ws`;
    const ws = new WebSocket(wsUrl);
    ws.binaryType = "arraybuffer";
    let nextSubmitId = 1;
    const pendingSubmits = new Map<number, (result: SubmitResult) => void>();

    // Answer OSC 10 (foreground) & OSC 11 (background) color queries so TUIs like
    // agy and opencode detect light/dark mode immediately without waiting for timeout.
    const osc10 = term.parser.registerOscHandler(10, (data) => {
      if (data === "?" && ws.readyState === WebSocket.OPEN) {
        ws.send(`\x1b]10;${oscColor(TERMINAL_THEMES[themeRef.current].foreground)}\x1b\\`);
        return true;
      }
      return false;
    });
    const osc11 = term.parser.registerOscHandler(11, (data) => {
      if (data === "?" && ws.readyState === WebSocket.OPEN) {
        ws.send(`\x1b]11;${oscColor(TERMINAL_THEMES[themeRef.current].background)}\x1b\\`);
        return true;
      }
      return false;
    });

    let lastCols = 0;
    let lastRows = 0;

    const syncSize = () => {
      try {
        fitAddon.fit();
      } catch {
        return;
      }
      if (term.cols > 0 && term.rows > 0 && (term.cols !== lastCols || term.rows !== lastRows)) {
        lastCols = term.cols;
        lastRows = term.rows;
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
        }
      }
    };

    const dataDisposable = term.onData((data) => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(data);
      }
    });

    const binaryDisposable = term.onBinary((data) => {
      if (ws.readyState !== WebSocket.OPEN) return;
      const bytes = new Uint8Array(data.length);
      for (let i = 0; i < data.length; i += 1) {
        bytes[i] = data.charCodeAt(i) & 0xff;
      }
      ws.send(bytes);
    });

    ws.onopen = () => {
      lastCols = 0;
      lastRows = 0;
      syncSize();
      if (autoFocusRef.current) term.focus();
      onConnectionChangeRef.current?.(true);
    };

    ws.onclose = () => {
      for (const settle of pendingSubmits.values()) settle("unknown");
      pendingSubmits.clear();
      onConnectionChangeRef.current?.(false);
    };

    ws.onmessage = (event) => {
      if (event.data instanceof ArrayBuffer) {
        term.write(new Uint8Array(event.data));
        return;
      }
      if (typeof event.data === "string") {
        try {
          const parsed = JSON.parse(event.data);
          if (parsed && parsed.type === "exit") {
            const code = parsed.exit_code ?? null;
            term.writeln(
              `\r\n\x1b[90m[Process exited${code !== null ? ` with code ${code}` : ""}]\x1b[0m`
            );
            onExitRef.current?.(code);
            return;
          }
          if (parsed && parsed.type === "submitted") {
            pendingSubmits.get(parsed.id)?.(parsed.ok ? "sent" : "failed");
            pendingSubmits.delete(parsed.id);
            return;
          }
        } catch {
          // plain text chunk
        }
        term.write(event.data);
      }
    };

    ws.onerror = () => {
      term.writeln("\r\n\x1b[31m[Terminal connection error]\x1b[0m");
    };

    const handle: XtermHandle = {
      sendText: (text: string) => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(text);
        }
        term.focus();
      },
      sendKeys: (data) => {
        if (ws.readyState === WebSocket.OPEN) ws.send(data);
      },
      submitPrompt: (text) => {
        if (ws.readyState !== WebSocket.OPEN) return Promise.resolve("failed");
        const id = nextSubmitId;
        nextSubmitId += 1;
        return new Promise((resolve) => {
          pendingSubmits.set(id, resolve);
          ws.send(JSON.stringify({ type: "submit", id, text }));
        });
      },
      applicationCursorKeys: () => term.modes.applicationCursorKeysMode,
      focus: () => term.focus(),
      fit: syncSize,
    };
    fitFnRef.current = syncSize;
    onReadyRef.current?.(handle);

    let rafId = 0;
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(syncSize);
    });
    ro.observe(container);

    // Initial fit after layout settles
    const initTimer = window.setTimeout(syncSize, 40);

    return () => {
      window.clearTimeout(initTimer);
      cancelAnimationFrame(rafId);
      ro.disconnect();
      detachTouchScroll();
      fitFnRef.current = null;
      onReadyRef.current?.(null);
      dataDisposable.dispose();
      binaryDisposable.dispose();
      osc10.dispose();
      osc11.dispose();
      ws.onclose = null;
      for (const settle of pendingSubmits.values()) settle("unknown");
      try {
        ws.close();
      } catch {
        // ignore
      }
      term.dispose();
      termRef.current = null;
    };
  }, [slug, sessionId]);

  useEffect(() => {
    const input = termRef.current?.textarea;
    if (input) input.inputMode = softKeyboard ? "text" : "none";
  }, [slug, sessionId, softKeyboard]);

  useEffect(() => {
    if (termRef.current) {
      termRef.current.options.theme = TERMINAL_THEMES[themeName];
    }
  }, [themeName]);

  useEffect(() => {
    const term = termRef.current;
    if (!term) return;
    if (fontFamily) term.options.fontFamily = fontFamily;
    term.options.fontSize = fontSize;
    fitFnRef.current?.();
  }, [fontFamily, fontSize]);

  return (
    <div
      ref={containerRef}
      onMouseDown={() => termRef.current?.focus()}
      className="h-full w-full touch-pinch-zoom overflow-hidden bg-white px-2 py-2 dark:bg-neutral-950"
    />
  );
}

export default XtermPane;
