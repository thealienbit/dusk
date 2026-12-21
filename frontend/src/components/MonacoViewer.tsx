import { DiffEditor, Editor, loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor";
import editorWorker from "monaco-editor/editor/editor.worker.js?worker";
import jsonWorker from "monaco-editor/language/json/json.worker.js?worker";
import cssWorker from "monaco-editor/language/css/css.worker.js?worker";
import htmlWorker from "monaco-editor/language/html/html.worker.js?worker";
import tsWorker from "monaco-editor/language/typescript/ts.worker.js?worker";

// Configure Monaco to load 100% locally (no CDN requests).
const g = globalThis as typeof globalThis & {
  MonacoEnvironment?: { getWorker: (_moduleId: unknown, label: string) => Worker };
};
if (!g.MonacoEnvironment) {
  g.MonacoEnvironment = {
    getWorker(_moduleId: unknown, label: string) {
      if (label === "json") return new jsonWorker();
      if (label === "css" || label === "scss" || label === "less") return new cssWorker();
      if (label === "html" || label === "handlebars" || label === "razor") return new htmlWorker();
      if (label === "typescript" || label === "javascript") return new tsWorker();
      return new editorWorker();
    },
  };
}
loader.config({ monaco });

let initialized = false;
function ensureThemes(m: typeof monaco) {
  if (initialized) return;
  initialized = true;

  // Read-only code review mode: disable built-in client-side lint/type squiggles
  // so missing project node_modules/tsconfig never show noisy false errors.
  try {
    const langs = m.languages as unknown as Record<string, Record<string, any>>;
    langs.typescript?.typescriptDefaults?.setDiagnosticsOptions?.({
      noSemanticValidation: true,
      noSyntaxValidation: true,
    });
    langs.typescript?.javascriptDefaults?.setDiagnosticsOptions?.({
      noSemanticValidation: true,
      noSyntaxValidation: true,
    });
    langs.json?.jsonDefaults?.setDiagnosticsOptions?.({ validate: false });
    langs.css?.cssDefaults?.setOptions?.({ validate: false });
    langs.css?.scssDefaults?.setOptions?.({ validate: false });
    langs.css?.lessDefaults?.setOptions?.({ validate: false });
  } catch {
    // ignore if monaco version changes language defaults API
  }

  m.editor.defineTheme("dusk-dark", {
    base: "vs-dark",
    inherit: true,
    rules: [],
    colors: {
      "editor.background": "#0a0a0a",
      "editorGutter.background": "#0a0a0a",
      "diffEditor.insertedTextBackground": "#16a34a26",
      "diffEditor.removedTextBackground": "#dc262626",
      "diffEditor.insertedLineBackground": "#16a34a1a",
      "diffEditor.removedLineBackground": "#dc26261a",
      "editor.lineHighlightBackground": "#171717",
    },
  });
  m.editor.defineTheme("dusk-light", {
    base: "vs",
    inherit: true,
    rules: [],
    colors: {
      "editor.background": "#ffffff",
      "editorGutter.background": "#ffffff",
      "diffEditor.insertedTextBackground": "#16a34a22",
      "diffEditor.removedTextBackground": "#dc262622",
      "diffEditor.insertedLineBackground": "#16a34a14",
      "diffEditor.removedLineBackground": "#dc262614",
    },
  });
}

export interface MonacoHandle {
  scrollLines: (delta: number) => void;
  scrollHalfPage: (dir: "down" | "up") => void;
  scrollToTop: () => void;
  scrollToBottom: () => void;
  goToDiff: (dir: "next" | "prev") => void;
  focus: () => void;
}

export interface MonacoViewerProps {
  mode: "code" | "diff";
  language: string;
  theme: "light" | "dark";
  code?: string;
  original?: string;
  modified?: string;
  sideBySide?: boolean;
  wordWrap?: boolean;
  onReady?: (handle: MonacoHandle | null) => void;
}

const SHARED_OPTIONS: monaco.editor.IStandaloneEditorConstructionOptions = {
  readOnly: true,
  domReadOnly: true,
  fontSize: 13,
  lineHeight: 20,
  fontFamily:
    '"SF Mono", Menlo, Monaco, "Cascadia Code", "JetBrains Mono", Consolas, monospace',
  minimap: { enabled: false },
  scrollBeyondLastLine: false,
  automaticLayout: true,
  renderWhitespace: "selection",
  smoothScrolling: true,
  padding: { top: 12, bottom: 16 },
  folding: true,
  links: false,
  contextmenu: true,
};

export function MonacoViewer({
  mode,
  language,
  theme,
  code = "",
  original = "",
  modified = "",
  sideBySide = true,
  wordWrap = false,
  onReady,
}: MonacoViewerProps) {
  const monacoTheme = theme === "dark" ? "dusk-dark" : "dusk-light";

  const bindCodeHandle = (ed: monaco.editor.IStandaloneCodeEditor) => {
    onReady?.({
      scrollLines: (delta) => {
        const cur = ed.getScrollTop();
        ed.setScrollTop(Math.max(0, cur + delta * 24));
      },
      scrollHalfPage: (dir) => {
        const info = ed.getLayoutInfo();
        const step = Math.max(120, Math.round(info.height * 0.5));
        ed.setScrollTop(Math.max(0, ed.getScrollTop() + (dir === "down" ? step : -step)));
      },
      scrollToTop: () => ed.setScrollTop(0),
      scrollToBottom: () => ed.setScrollTop(ed.getScrollHeight()),
      goToDiff: () => {},
      focus: () => ed.focus(),
    });
  };

  const bindDiffHandle = (diffEd: monaco.editor.IStandaloneDiffEditor) => {
    const mod = diffEd.getModifiedEditor();
    onReady?.({
      scrollLines: (delta) => {
        const cur = mod.getScrollTop();
        mod.setScrollTop(Math.max(0, cur + delta * 24));
      },
      scrollHalfPage: (dir) => {
        const info = mod.getLayoutInfo();
        const step = Math.max(120, Math.round(info.height * 0.5));
        mod.setScrollTop(Math.max(0, mod.getScrollTop() + (dir === "down" ? step : -step)));
      },
      scrollToTop: () => mod.setScrollTop(0),
      scrollToBottom: () => mod.setScrollTop(mod.getScrollHeight()),
      goToDiff: (dir) => {
        diffEd.goToDiff(dir === "next" ? "next" : "previous");
      },
      focus: () => mod.focus(),
    });
  };

  if (mode === "diff") {
    return (
      <DiffEditor
        height="100%"
        language={language}
        theme={monacoTheme}
        original={original}
        modified={modified}
        beforeMount={ensureThemes}
        onMount={bindDiffHandle}
        keepCurrentOriginalModel
        keepCurrentModifiedModel
        options={{
          ...SHARED_OPTIONS,
          originalEditable: false,
          renderSideBySide: sideBySide,
          useInlineViewWhenSpaceIsLimited: false,
          ignoreTrimWhitespace: false,
          wordWrap: wordWrap ? "on" : "off",
        }}
      />
    );
  }

  return (
    <Editor
      height="100%"
      language={language}
      theme={monacoTheme}
      value={code}
      beforeMount={ensureThemes}
      onMount={bindCodeHandle}
      keepCurrentModel
      options={{
        ...SHARED_OPTIONS,
        wordWrap: wordWrap ? "on" : "off",
      }}
    />
  );
}

export default MonacoViewer;
