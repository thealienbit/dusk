import { useEffect, useRef } from "react";
import { Terminal, type ITheme } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { WebLinksAddon } from "@xterm/addon-web-links";
import "@xterm/xterm/css/xterm.css";
import { dispatchDuskCommand, matchTerminalEscapeKey } from "../keybindings";
import { useSettings } from "../settings";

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
  theme: "light" | "dark";
  /** Take keyboard focus once connected. */
  autoFocus?: boolean;
  onConnectionChange?: (connected: boolean) => void;
  onExit?: (exitCode: number | null) => void;
  onReady?: (handle: XtermHandle | null) => void;
}

const DARK_THEME: ITheme = {
  background: "#0a0a0a",
  foreground: "#b8bcc6",
  cursor: "#c8ccd4",
  cursorAccent: "#0a0a0a",
  selectionBackground: "rgba(255, 255, 255, 0.16)",
  black: "#1a1b1e",
  red: "#e06c75",
  green: "#7ec699",
  yellow: "#d9b574",
  blue: "#7aa2f7",
  magenta: "#b894e8",
  cyan: "#6bc5d2",
  white: "#b8bcc6",
  brightBlack: "#636875",
  brightRed: "#ea8a92",
  brightGreen: "#98d4ae",
  brightYellow: "#e5c890",
  brightBlue: "#94b5f9",
  brightMagenta: "#c9acef",
  brightCyan: "#89d3de",
  brightWhite: "#d4d7df",
};

const LIGHT_THEME: ITheme = {
  background: "#ffffff",
  foreground: "#32363e",
  cursor: "#32363e",
  cursorAccent: "#ffffff",
  selectionBackground: "rgba(23, 23, 23, 0.14)",
  black: "#2e3138",
  red: "#c93b47",
  green: "#257a4a",
  yellow: "#a37316",
  blue: "#2e5ec9",
  magenta: "#7e3ec2",
  cyan: "#197c8c",
  white: "#d4d4d8",
  brightBlack: "#717682",
  brightRed: "#dc4c58",
  brightGreen: "#2f945b",
  brightYellow: "#bd8820",
  brightBlue: "#3f70db",
  brightMagenta: "#9352d6",
  brightCyan: "#2492a3",
  brightWhite: "#f4f4f5",
};

export function XtermPane({
  slug,
  sessionId,
  theme,
  autoFocus = true,
  onConnectionChange,
  onExit,
  onReady,
}: XtermPaneProps) {
  const { settings } = useSettings();
  const fontFamily = settings.editor.terminal_font_family;
  const fontSize = settings.editor.terminal_font_size;

  const containerRef = useRef<HTMLDivElement | null>(null);
  const termRef = useRef<Terminal | null>(null);
  const fitFnRef = useRef<(() => void) | null>(null);
  const themeRef = useRef(theme);
  const fontFamilyRef = useRef(fontFamily);
  const fontSizeRef = useRef(fontSize);
  const autoFocusRef = useRef(autoFocus);
  const onConnectionChangeRef = useRef(onConnectionChange);
  const onExitRef = useRef(onExit);
  const onReadyRef = useRef(onReady);
  themeRef.current = theme;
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
      fontSize: fontSizeRef.current || 13,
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
      theme: themeRef.current === "dark" ? DARK_THEME : LIGHT_THEME,
    });
    const fitAddon = new FitAddon();
    const linksAddon = new WebLinksAddon();
    term.loadAddon(fitAddon);
    term.loadAddon(linksAddon);
    term.open(container);
    termRef.current = term;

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
        const rgb = themeRef.current === "dark" ? "b8b8/bcbc/c6c6" : "3232/3636/3e3e";
        ws.send(`\x1b]10;rgb:${rgb}\x1b\\`);
        return true;
      }
      return false;
    });
    const osc11 = term.parser.registerOscHandler(11, (data) => {
      if (data === "?" && ws.readyState === WebSocket.OPEN) {
        const rgb = themeRef.current === "dark" ? "0a0a/0a0a/0a0a" : "ffff/ffff/ffff";
        ws.send(`\x1b]11;rgb:${rgb}\x1b\\`);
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
    if (termRef.current) {
      termRef.current.options.theme = theme === "dark" ? DARK_THEME : LIGHT_THEME;
    }
  }, [theme]);

  useEffect(() => {
    const term = termRef.current;
    if (!term) return;
    if (fontFamily) term.options.fontFamily = fontFamily;
    if (fontSize) term.options.fontSize = fontSize;
    fitFnRef.current?.();
  }, [fontFamily, fontSize]);

  return (
    <div
      ref={containerRef}
      onMouseDown={() => termRef.current?.focus()}
      className="h-full w-full overflow-hidden bg-white px-2 py-2 dark:bg-[#0a0a0a]"
    />
  );
}

export default XtermPane;
