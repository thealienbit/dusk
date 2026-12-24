import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "path";

/**
 * Work around a Rollup + esbuild minification bug on @xterm/xterm@6.0.0's
 * ESM bundle where `let r; (...)(r ||= {});` inside `requestMode` loses its
 * `let r;` binding during tree-shaking and crashes with ReferenceError on
 * DECRQM sequences (`\x1b[?2026$p`) sent by TUIs like agy and opencode.
 */
function fixXtermRequestModePlugin(): Plugin {
  return {
    name: "fix-xterm-request-mode",
    transform(code, id) {
      if (!id.includes("@xterm/xterm")) return null;
      const fixed = code.replace(
        /requestMode\(([^)]+)\)\{let (\w+);(\([^;]+?\))\(\2\|\|=\{\}\);/,
        "requestMode($1){$3({});"
      );
      return fixed === code ? null : { code: fixed, map: null };
    },
  };
}

export default defineConfig({
  plugins: [fixXtermRequestModePlugin(), react(), tailwindcss()],
  base: "/",
  define: {
    "process.env.IS_PREACT": JSON.stringify("false"),
  },
  build: {
    outDir: path.resolve(__dirname, "../src/dusk/ui/static"),
    emptyOutDir: true,
    sourcemap: false,
  },
  server: {
    port: 5173,
    // The same rule as in src/dusk/ui/guard.py, because this server sends the pages itself
    headers: { "Content-Security-Policy": "frame-ancestors 'self'" },
    proxy: {
      "/api": {
        // DUSK_API_URL points the dev server at a dev backend; ws is needed by terminals.
        target: process.env.DUSK_API_URL || "http://127.0.0.1:4173",
        ws: true,
      },
    },
  },
});
