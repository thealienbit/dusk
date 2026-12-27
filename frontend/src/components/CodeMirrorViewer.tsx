import { useEffect, useRef } from "react";
import { EditorState, RangeSetBuilder, type Extension } from "@codemirror/state";
import {
  EditorView,
  GutterMarker,
  drawSelection,
  gutter,
  gutterLineClass,
  highlightSpecialChars,
  keymap,
  lineNumbers,
} from "@codemirror/view";
import {
  HighlightStyle,
  StreamLanguage,
  bracketMatching,
  foldGutter,
  foldKeymap,
  syntaxHighlighting,
} from "@codemirror/language";
import { defaultKeymap } from "@codemirror/commands";
import { highlightSelectionMatches, search, searchKeymap } from "@codemirror/search";
import { MergeView, getChunks, unifiedMergeView } from "@codemirror/merge";
import { tags as t } from "@lezer/highlight";
import { javascript } from "@codemirror/lang-javascript";
import { python } from "@codemirror/lang-python";
import { json } from "@codemirror/lang-json";
import { css } from "@codemirror/lang-css";
import { html } from "@codemirror/lang-html";
import { markdown } from "@codemirror/lang-markdown";
import { yaml } from "@codemirror/lang-yaml";
import { sql } from "@codemirror/lang-sql";
import { rust } from "@codemirror/lang-rust";
import { go } from "@codemirror/lang-go";
import { cpp } from "@codemirror/lang-cpp";
import { java } from "@codemirror/lang-java";
import { xml } from "@codemirror/lang-xml";
import { shell } from "@codemirror/legacy-modes/mode/shell";
import { toml } from "@codemirror/legacy-modes/mode/toml";
import { dockerFile } from "@codemirror/legacy-modes/mode/dockerfile";
import { lua } from "@codemirror/legacy-modes/mode/lua";
import { ruby } from "@codemirror/legacy-modes/mode/ruby";
import type { FileLineChanges } from "../api";
import { useSettings } from "../settings";

export interface CodeViewerHandle {
  scrollLines: (delta: number) => void;
  scrollHalfPage: (dir: "up" | "down") => void;
  scrollToTop: () => void;
  scrollToBottom: () => void;
  goToDiff: (dir: "next" | "prev") => void;
}

interface CodeMirrorViewerProps {
  mode: "code" | "diff";
  language: string;
  filePath?: string;
  theme: "light" | "dark";
  code: string;
  original?: string;
  modified?: string;
  lineChanges?: FileLineChanges | null;
  sideBySide?: boolean;
  wordWrap?: boolean;
  /** For small screens: narrower gutters, and text no larger than fits about 45 characters. */
  compact?: boolean;
  onReady?: (handle: CodeViewerHandle | null) => void;
}

export function getLanguageExtension(language: string, filePath?: string): Extension {
  const lowerPath = (filePath || "").toLowerCase();
  switch (language) {
    case "typescript":
      return javascript({ typescript: true, jsx: lowerPath.endsWith(".tsx") });
    case "javascript":
      return javascript({ typescript: false, jsx: lowerPath.endsWith(".jsx") });
    case "python":
      return python();
    case "json":
      return json();
    case "css":
    case "scss":
    case "less":
      return css();
    case "html":
      return html();
    case "markdown":
      return markdown();
    case "yaml":
      return yaml();
    case "sql":
      return sql();
    case "rust":
      return rust();
    case "go":
      return go();
    case "c":
    case "cpp":
    case "csharp":
      return cpp();
    case "java":
    case "kotlin":
      return java();
    case "xml":
      return xml();
    case "shell":
      return StreamLanguage.define(shell);
    case "ini":
      return StreamLanguage.define(toml);
    case "dockerfile":
      return StreamLanguage.define(dockerFile);
    case "lua":
      return StreamLanguage.define(lua);
    case "ruby":
      return StreamLanguage.define(ruby);
    default:
      return [];
  }
}

export const DARK_HIGHLIGHT = HighlightStyle.define([
  { tag: [t.keyword, t.operatorKeyword, t.modifier, t.controlKeyword], color: "#bb9af7" },
  { tag: [t.function(t.variableName), t.function(t.propertyName)], color: "#7aa2f7" },
  { tag: [t.className, t.typeName, t.namespace], color: "#2ac3de" },
  { tag: [t.string, t.special(t.string)], color: "#9ece6a" },
  { tag: [t.number, t.bool, t.null, t.atom], color: "#ff9e64" },
  { tag: [t.propertyName, t.attributeName], color: "#73daca" },
  { tag: [t.comment, t.lineComment, t.blockComment], color: "#717d8a", fontStyle: "italic" },
  { tag: [t.operator, t.punctuation], color: "#89ddff" },
  { tag: [t.tagName], color: "#f7768e" },
  { tag: [t.variableName], color: "#c0caf5" },
  { tag: [t.heading], color: "#7aa2f7", fontWeight: "600" },
  { tag: [t.link, t.url], color: "#7dcfff", textDecoration: "underline" },
  { tag: [t.invalid], color: "#f87171" },
]);

export const LIGHT_HIGHLIGHT = HighlightStyle.define([
  { tag: [t.keyword, t.operatorKeyword, t.modifier, t.controlKeyword], color: "#7c3aed" },
  { tag: [t.function(t.variableName), t.function(t.propertyName)], color: "#1d4ed8" },
  { tag: [t.className, t.typeName, t.namespace], color: "#0e7490" },
  { tag: [t.string, t.special(t.string)], color: "#15803d" },
  { tag: [t.number, t.bool, t.null, t.atom], color: "#c2410c" },
  { tag: [t.propertyName, t.attributeName], color: "#0369a1" },
  { tag: [t.comment, t.lineComment, t.blockComment], color: "#737373", fontStyle: "italic" },
  { tag: [t.operator, t.punctuation], color: "#525252" },
  { tag: [t.tagName], color: "#be123c" },
  { tag: [t.variableName], color: "#171717" },
  { tag: [t.heading], color: "#1d4ed8", fontWeight: "600" },
  { tag: [t.link, t.url], color: "#0284c7", textDecoration: "underline" },
  { tag: [t.invalid], color: "#dc2626" },
]);

export function buildBaseTheme(theme: "light" | "dark", fontFamily: string, fontSize: number): Extension {
  const isDark = theme === "dark";
  return EditorView.theme(
    {
      "&": {
        height: "100%",
        backgroundColor: isDark ? "var(--color-neutral-950)" : "#ffffff",
        color: isDark ? "var(--color-neutral-200)" : "#171717",
        fontFamily,
        fontSize: `${fontSize}px`,
      },
      ".cm-scroller": {
        overflow: "auto",
        fontFamily,
        lineHeight: "1.6",
      },
      ".cm-content": {
        padding: "10px 0 36px 0",
        caretColor: "transparent",
      },
      ".cm-line": {
        padding: "0 16px 0 10px",
      },
      ".cm-gutters": {
        backgroundColor: isDark ? "var(--color-neutral-950)" : "#fafafa",
        color: isDark ? "var(--color-neutral-600)" : "#a3a3a3",
        borderRight: isDark ? "1px solid var(--color-neutral-800)" : "1px solid #e5e5e5",
        userSelect: "none",
      },
      ".cm-lineNumbers .cm-gutterElement": {
        padding: "0 10px 0 14px",
        minWidth: "46px",
        transition: "background-color 120ms ease",
      },
      ".cm-foldGutter .cm-gutterElement": {
        padding: "0 4px 0 2px",
        color: isDark ? "var(--color-neutral-600)" : "#a3a3a3",
      },
      ".cm-git-gutter": {
        width: "6px",
      },
      ".cm-git-gutter .cm-gutterElement": {
        padding: "0",
        width: "6px",
        display: "flex",
        alignItems: "stretch",
        justifyContent: "center",
      },
      ".cm-git-bar-added": {
        width: "3px",
        height: "100%",
        backgroundColor: isDark ? "#22c55e" : "#16a34a",
        borderRadius: "1px",
      },
      ".cm-git-bar-modified": {
        width: "3px",
        height: "100%",
        backgroundColor: isDark ? "#38bdf8" : "#2563eb",
        borderRadius: "1px",
      },
      ".cm-git-bar-deleted": {
        width: "0",
        height: "0",
        alignSelf: "flex-end",
        borderTop: "4px solid transparent",
        borderBottom: "4px solid transparent",
        borderLeft: isDark ? "5px solid #f43f5e" : "5px solid #e11d48",
      },
      // Highlight the line-number bar itself on lines with git changes
      ".cm-lineNumbers .cm-gutterElement.cm-git-ln-added": {
        backgroundColor: isDark ? "rgba(34, 197, 94, 0.16)" : "rgba(22, 163, 74, 0.13)",
        color: isDark ? "#86efac" : "#15803d",
        fontWeight: "600",
      },
      ".cm-lineNumbers .cm-gutterElement.cm-git-ln-modified": {
        backgroundColor: isDark ? "rgba(56, 189, 248, 0.16)" : "rgba(37, 99, 235, 0.12)",
        color: isDark ? "#7dd3fc" : "#1d4ed8",
        fontWeight: "600",
      },
      ".cm-lineNumbers .cm-gutterElement.cm-git-ln-deleted": {
        boxShadow: isDark ? "inset 0 -2px 0 0 #f43f5e" : "inset 0 -2px 0 0 #e11d48",
        color: isDark ? "#fda4af" : "#be123c",
      },
      "&.cm-focused": {
        outline: "none",
      },
      ".cm-selectionBackground, ::selection": {
        backgroundColor: isDark ? "rgba(122, 162, 247, 0.25) !important" : "rgba(37, 99, 235, 0.18) !important",
      },
      ".cm-selectionMatch": {
        backgroundColor: isDark ? "rgba(255, 158, 100, 0.2)" : "rgba(234, 179, 8, 0.24)",
      },
      ".cm-panels": {
        backgroundColor: isDark ? "var(--color-neutral-900)" : "#f5f5f5",
        color: isDark ? "var(--color-neutral-200)" : "#171717",
        borderBottom: isDark ? "1px solid var(--color-neutral-800)" : "1px solid #e5e5e5",
      },
      ".cm-search": {
        fontSize: "12px",
        padding: "6px 10px",
      },
      ".cm-search input": {
        backgroundColor: isDark ? "var(--color-neutral-950)" : "#ffffff",
        color: isDark ? "var(--color-neutral-100)" : "#171717",
        border: isDark ? "1px solid var(--color-neutral-700)" : "1px solid #d4d4d4",
        borderRadius: "4px",
        padding: "2px 6px",
      },
      ".cm-search button": {
        backgroundImage: "none",
        backgroundColor: isDark ? "var(--color-neutral-800)" : "#e5e5e5",
        color: isDark ? "var(--color-neutral-200)" : "#171717",
        border: "none",
        borderRadius: "4px",
        padding: "2px 8px",
        cursor: "pointer",
      },
      // Merge / Diff view colors
      ".cm-changedLine": {
        backgroundColor: isDark ? "rgba(34, 197, 94, 0.11)" : "rgba(22, 163, 74, 0.10)",
      },
      ".cm-deletedChunk": {
        backgroundColor: isDark ? "rgba(244, 63, 94, 0.11)" : "rgba(225, 29, 72, 0.08)",
      },
      ".cm-changedText": {
        backgroundColor: isDark ? "rgba(34, 197, 94, 0.24)" : "rgba(22, 163, 74, 0.22)",
        backgroundImage: "none",
      },
      ".cm-deletedChunk .cm-deletedText": {
        backgroundColor: isDark ? "rgba(244, 63, 94, 0.24)" : "rgba(225, 29, 72, 0.20)",
        backgroundImage: "none",
      },
      ".cm-collapsedLines": {
        backgroundColor: isDark ? "var(--color-neutral-900)" : "#f5f5f5",
        color: isDark ? "var(--color-neutral-500)" : "#737373",
        borderTop: isDark ? "1px solid var(--color-neutral-800)" : "1px solid #e5e5e5",
        borderBottom: isDark ? "1px solid var(--color-neutral-800)" : "1px solid #e5e5e5",
        fontSize: "11px",
        padding: "3px 12px",
      },
      ".cm-mergeView": {
        height: "100%",
      },
      ".cm-mergeViewEditors": {
        height: "100%",
      },
      ".cm-mergeViewEditor": {
        height: "100%",
        overflow: "hidden",
      },
    },
    { dark: isDark }
  );
}

const COMPACT_FONT_SIZE = 12;
/**
 * With the default limit of 500, a large file with many changes is shown as deleted and added again.
 * The timeout, in milliseconds, keeps a slow device responsive.
 */
const DIFF_CONFIG = { scanLimit: 5000, timeout: 1000 };
const COMPACT_THEME = EditorView.theme({
  ".cm-line": { padding: "0 10px 0 6px" },
  ".cm-lineNumbers .cm-gutterElement": { padding: "0 6px 0 8px", minWidth: "0" },
  ".cm-collapsedLines": { fontSize: "13px", padding: "10px 12px" },
});

class GitBarMarker extends GutterMarker {
  readonly cls: string;
  readonly title: string;
  constructor(cls: string, title: string) {
    super();
    this.cls = cls;
    this.title = title;
  }
  toDOM() {
    const el = document.createElement("div");
    el.className = this.cls;
    el.title = this.title;
    return el;
  }
}

class GitLineClassMarker extends GutterMarker {
  readonly elementClass: string;
  constructor(elementClass: string) {
    super();
    this.elementClass = elementClass;
  }
}

const ADDED_BAR = new GitBarMarker("cm-git-bar-added", "Added line");
const MODIFIED_BAR = new GitBarMarker("cm-git-bar-modified", "Modified line");
const DELETED_BAR = new GitBarMarker("cm-git-bar-deleted", "Deleted lines below");

const ADDED_LN = new GitLineClassMarker("cm-git-ln-added");
const MODIFIED_LN = new GitLineClassMarker("cm-git-ln-modified");
const DELETED_LN = new GitLineClassMarker("cm-git-ln-deleted");

function buildGitGutterExtensions(
  content: string,
  lineChanges?: FileLineChanges | null
): { extensions: Extension[]; hunkStartLines: number[] } {
  if (!lineChanges) {
    return { extensions: [], hunkStartLines: [] };
  }
  const addedSet = new Set(lineChanges.added || []);
  const modifiedSet = new Set(lineChanges.modified || []);
  const deletedSet = new Set(lineChanges.deleted || []);

  if (addedSet.size === 0 && modifiedSet.size === 0 && deletedSet.size === 0) {
    return { extensions: [], hunkStartLines: [] };
  }

  // Build ordered line-number -> kind map & compute contiguous hunk start lines for ]c / [c
  const changedLines = Array.from(
    new Set([...addedSet, ...modifiedSet, ...deletedSet])
  ).sort((a, b) => a - b);

  const hunkStartLines: number[] = [];
  for (let i = 0; i < changedLines.length; i += 1) {
    if (i === 0 || changedLines[i] > changedLines[i - 1] + 1) {
      hunkStartLines.push(changedLines[i]);
    }
  }

  // Compute byte offsets of each 1-based line in content
  const lineStarts: number[] = [0];
  for (let i = 0; i < content.length; i += 1) {
    if (content.charCodeAt(i) === 10) {
      lineStarts.push(i + 1);
    }
  }
  const totalLines = lineStarts.length;

  const barBuilder = new RangeSetBuilder<GutterMarker>();
  const lnBuilder = new RangeSetBuilder<GutterMarker>();

  for (const ln of changedLines) {
    if (ln < 1 || ln > totalLines) continue;
    const pos = lineStarts[ln - 1];
    if (addedSet.has(ln)) {
      barBuilder.add(pos, pos, ADDED_BAR);
      lnBuilder.add(pos, pos, ADDED_LN);
    } else if (modifiedSet.has(ln)) {
      barBuilder.add(pos, pos, MODIFIED_BAR);
      lnBuilder.add(pos, pos, MODIFIED_LN);
    } else if (deletedSet.has(ln)) {
      barBuilder.add(pos, pos, DELETED_BAR);
      lnBuilder.add(pos, pos, DELETED_LN);
    }
  }

  const barMarkers = barBuilder.finish();
  const lnMarkers = lnBuilder.finish();

  const gitBarGutter = gutter({
    class: "cm-git-gutter",
    markers: () => barMarkers,
    initialSpacer: () => ADDED_BAR,
  });

  return {
    extensions: [gitBarGutter, gutterLineClass.of(lnMarkers)],
    hunkStartLines,
  };
}

export function CodeMirrorViewer({
  mode,
  language,
  filePath,
  theme,
  code,
  original = "",
  modified = "",
  lineChanges,
  sideBySide = true,
  wordWrap = false,
  compact = false,
  onReady,
}: CodeMirrorViewerProps) {
  const { settings } = useSettings();
  const fontFamily = settings.editor.terminal_font_family;
  const savedFontSize = settings.editor.terminal_font_size;
  const fontSize = compact ? Math.min(savedFontSize || 13, COMPACT_FONT_SIZE) : savedFontSize;

  const containerRef = useRef<HTMLDivElement | null>(null);
  const onReadyRef = useRef(onReady);
  onReadyRef.current = onReady;

  useEffect(() => {
    const parent = containerRef.current;
    if (!parent) return;

    const baseExtensions: Extension[] = [
      EditorState.readOnly.of(true),
      EditorView.editable.of(false),
      highlightSpecialChars(),
      drawSelection(),
      bracketMatching(),
      highlightSelectionMatches(),
      search({ top: true }),
      keymap.of([...searchKeymap, ...foldKeymap, ...defaultKeymap]),
      getLanguageExtension(language, filePath),
      syntaxHighlighting(theme === "dark" ? DARK_HIGHLIGHT : LIGHT_HIGHLIGHT),
      compact ? COMPACT_THEME : [], // the first theme wins
      buildBaseTheme(theme, fontFamily, fontSize),
    ];
    // Folding needs a precise pointer, and its gutter takes room from the code
    const folding = compact ? [] : foldGutter();

    if (wordWrap) {
      baseExtensions.push(EditorView.lineWrapping);
    }

    let singleView: EditorView | null = null;
    let mergeView: MergeView | null = null;
    let hunkCursor = -1;

    if (mode === "diff" && sideBySide) {
      const sideExts: Extension[] = [lineNumbers(), folding, ...baseExtensions];
      mergeView = new MergeView({
        a: { doc: original, extensions: sideExts },
        b: { doc: modified, extensions: sideExts },
        parent,
        collapseUnchanged: { margin: 3, minSize: 4 },
        diffConfig: DIFF_CONFIG,
        highlightChanges: true,
        gutter: true,
      });

      const scrollTarget = () => mergeView?.b.scrollDOM || null;
      onReadyRef.current?.({
        scrollLines: (delta) => {
          const el = scrollTarget();
          el?.scrollBy({ top: delta * 28, behavior: "auto" });
        },
        scrollHalfPage: (dir) => {
          const el = scrollTarget();
          if (!el) return;
          const amount = Math.max(120, el.clientHeight * 0.5);
          el.scrollBy({ top: dir === "down" ? amount : -amount, behavior: "smooth" });
        },
        scrollToTop: () => {
          scrollTarget()?.scrollTo({ top: 0, behavior: "smooth" });
        },
        scrollToBottom: () => {
          const el = scrollTarget();
          if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
        },
        goToDiff: (dir) => {
          if (!mergeView || mergeView.chunks.length === 0) return;
          const total = mergeView.chunks.length;
          hunkCursor =
            dir === "next"
              ? (hunkCursor + 1) % total
              : (hunkCursor - 1 + total) % total;
          const chunk = mergeView.chunks[hunkCursor];
          mergeView.b.dispatch({
            effects: EditorView.scrollIntoView(chunk.fromB, { y: "center" }),
          });
        },
      });
    } else if (mode === "diff" && !sideBySide) {
      singleView = new EditorView({
        doc: modified,
        extensions: [
          lineNumbers(),
          folding,
          ...baseExtensions,
          unifiedMergeView({
            original,
            highlightChanges: true,
            gutter: true,
            mergeControls: false,
            collapseUnchanged: { margin: 3, minSize: 4 },
            diffConfig: DIFF_CONFIG,
          }),
        ],
        parent,
      });

      onReadyRef.current?.({
        scrollLines: (delta) => {
          singleView?.scrollDOM.scrollBy({ top: delta * 28, behavior: "auto" });
        },
        scrollHalfPage: (dir) => {
          if (!singleView) return;
          const amount = Math.max(120, singleView.scrollDOM.clientHeight * 0.5);
          singleView.scrollDOM.scrollBy({
            top: dir === "down" ? amount : -amount,
            behavior: "smooth",
          });
        },
        scrollToTop: () => {
          singleView?.scrollDOM.scrollTo({ top: 0, behavior: "smooth" });
        },
        scrollToBottom: () => {
          if (singleView) {
            singleView.scrollDOM.scrollTo({
              top: singleView.scrollDOM.scrollHeight,
              behavior: "smooth",
            });
          }
        },
        goToDiff: (dir) => {
          const chunks = singleView && getChunks(singleView.state)?.chunks;
          if (!singleView || !chunks || chunks.length === 0) return;
          const total = chunks.length;
          hunkCursor =
            dir === "next"
              ? (hunkCursor + 1) % total
              : (hunkCursor - 1 + total) % total;
          // Lines deleted at the end of the file start past the last character
          const from = Math.min(chunks[hunkCursor].fromB, singleView.state.doc.length);
          singleView.dispatch({
            effects: EditorView.scrollIntoView(from, { y: "center" }),
          });
        },
      });
    } else {
      const { extensions: gitExts, hunkStartLines } = buildGitGutterExtensions(
        code,
        lineChanges
      );
      singleView = new EditorView({
        doc: code,
        extensions: [lineNumbers(), ...gitExts, folding, ...baseExtensions],
        parent,
      });

      onReadyRef.current?.({
        scrollLines: (delta) => {
          singleView?.scrollDOM.scrollBy({ top: delta * 28, behavior: "auto" });
        },
        scrollHalfPage: (dir) => {
          if (!singleView) return;
          const amount = Math.max(120, singleView.scrollDOM.clientHeight * 0.5);
          singleView.scrollDOM.scrollBy({
            top: dir === "down" ? amount : -amount,
            behavior: "smooth",
          });
        },
        scrollToTop: () => {
          singleView?.scrollDOM.scrollTo({ top: 0, behavior: "smooth" });
        },
        scrollToBottom: () => {
          if (singleView) {
            singleView.scrollDOM.scrollTo({
              top: singleView.scrollDOM.scrollHeight,
              behavior: "smooth",
            });
          }
        },
        goToDiff: (dir) => {
          if (!singleView || hunkStartLines.length === 0) return;
          const total = hunkStartLines.length;
          hunkCursor =
            dir === "next"
              ? (hunkCursor + 1) % total
              : (hunkCursor - 1 + total) % total;
          const targetLine = Math.min(hunkStartLines[hunkCursor], singleView.state.doc.lines);
          const lineInfo = singleView.state.doc.line(targetLine);
          singleView.dispatch({
            effects: EditorView.scrollIntoView(lineInfo.from, { y: "center" }),
          });
        },
      });
    }

    return () => {
      onReadyRef.current?.(null);
      mergeView?.destroy();
      singleView?.destroy();
    };
  }, [
    mode,
    language,
    filePath,
    theme,
    code,
    original,
    modified,
    lineChanges,
    sideBySide,
    wordWrap,
    compact,
    fontFamily,
    fontSize,
  ]);

  return (
    <div
      ref={containerRef}
      className="h-full w-full overflow-hidden bg-white dark:bg-neutral-950"
    />
  );
}

export default CodeMirrorViewer;
