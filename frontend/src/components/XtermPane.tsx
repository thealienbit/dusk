import { useEffect, useRef } from "react";
import { Terminal, type ITheme } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { WebLinksAddon } from "@xterm/addon-web-links";
import "@xterm/xterm/css/xterm.css";
import { dispatchDuskCommand, matchTerminalEscapeKey } from "../keybindings";

export interface XtermHandle {
  sendText: (text: string) => void;
  focus: () => void;
  fit: () => void;
}

interface XtermPaneProps {
  slug: string;
  sessionId: string;
  theme: "light" | "dark";
  onExit?: (exitCode: number | null) => void;
  onReady?: (handle: XtermHandle | null) => void;
}

const DARK_THEME: ITheme = {
  background: "#0a0a0a",
  foreground: "#e5e5e5",
  cursor: "#f5f5f5",
  cursorAccent: "#0a0a0a",
  selectionBackground: "rgba(255, 255, 255, 0.22)",
  black: "#171717",
  red: "#f87171",
  green: "#4ade80",
  yellow: "#facc15",
  blue: "#60a5fa",
  magenta: "#c084fc",
  cyan: "#22d3ee",
  white: "#e5e5e5",
  brightBlack: "#737373",
  brightRed: "#fca5a5",
  brightGreen: "#86efac",
  brightYellow: "#fde047",
  brightBlue: "#93c5fd",
  brightMagenta: "#d8b4fe",
  brightCyan: "#67e8f9",
  brightWhite: "#ffffff",
};

const LIGHT_THEME: ITheme = {
  background: "#ffffff",
  foreground: "#171717",
  cursor: "#171717",
  cursorAccent: "#ffffff",
  selectionBackground: "rgba(23, 23, 23, 0.16)",
  black: "#171717",
  red: "#dc2626",
  green: "#16a34a",
  yellow: "#ca8a04",
  blue: "#2563eb",
  magenta: "#9333ea",
  cyan: "#0891b2",
  white: "#e5e5e5",
  brightBlack: "#737373",
  brightRed: "#ef4444",
  brightGreen: "#22c55e",
  brightYellow: "#eab308",
  brightBlue: "#3b82f6",
  brightMagenta: "#a855f7",
  brightCyan: "#06b6d4",
  brightWhite: "#fafafa",
};

export function XtermPane({
  slug,
  sessionId,
  theme,
  onExit,
  onReady,
}: XtermPaneProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const termRef = useRef<Terminal | null>(null);
  const themeRef = useRef(theme);
  const onExitRef = useRef(onExit);
  const onReadyRef = useRef(onReady);
  themeRef.current = theme;
  onExitRef.current = onExit;
  onReadyRef.current = onReady;

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const term = new Terminal({
      cursorBlink: true,
      fontSize: 13,
      lineHeight: 1.32,
      fontFamily:
        '"SF Mono", Menlo, Monaco, "Cascadia Code", "JetBrains Mono", Consolas, monospace',
      scrollback: 5000,
      convertEol: false,
      macOptionClickForcesSelection: true,
      theme: theme === "dark" ? DARK_THEME : LIGHT_THEME,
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

    // Answer OSC 10 (foreground) & OSC 11 (background) color queries so TUIs like
    // agy and opencode detect light/dark mode immediately without waiting for timeout.
    const osc10 = term.parser.registerOscHandler(10, (data) => {
      if (data === "?" && ws.readyState === WebSocket.OPEN) {
        const rgb = themeRef.current === "dark" ? "e5e5/e5e5/e5e5" : "1717/1717/1717";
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
      term.focus();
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
      focus: () => term.focus(),
      fit: syncSize,
    };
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
      onReadyRef.current?.(null);
      dataDisposable.dispose();
      binaryDisposable.dispose();
      osc10.dispose();
      osc11.dispose();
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

  return (
    <div
      ref={containerRef}
      onMouseDown={() => termRef.current?.focus()}
      className="h-full w-full overflow-hidden bg-white px-2 py-2 dark:bg-[#0a0a0a]"
    />
  );
}

export default XtermPane;
