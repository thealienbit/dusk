import { useEffect, useRef } from "react";
import { EditorState } from "@codemirror/state";
import { EditorView, drawSelection, highlightActiveLine, keymap, lineNumbers } from "@codemirror/view";
import { bracketMatching, indentUnit, syntaxHighlighting } from "@codemirror/language";
import { defaultKeymap, history, historyKeymap, indentWithTab } from "@codemirror/commands";
import { highlightSelectionMatches, search, searchKeymap } from "@codemirror/search";
import { useSettings } from "../settings";
import { useTheme } from "../theme";
import {
  DARK_HIGHLIGHT,
  LIGHT_HIGHLIGHT,
  buildBaseTheme,
  getLanguageExtension,
} from "./CodeMirrorViewer";

interface CodeMirrorEditorProps {
  /** The text to start from. Give the component a new `key` to load another one. */
  initialText: string;
  language: string;
  label: string;
  onChange: (text: string) => void;
  onSave: () => void;
}

/** An editable text field with line numbers and syntax colouring. */
export default function CodeMirrorEditor({
  initialText,
  language,
  label,
  onChange,
  onSave,
}: CodeMirrorEditorProps) {
  const { settings } = useSettings();
  const { theme } = useTheme();
  const fontFamily = settings.editor.terminal_font_family;
  const fontSize = settings.editor.terminal_font_size;

  const containerRef = useRef<HTMLDivElement | null>(null);
  const textRef = useRef(initialText);
  const callbacks = useRef({ onChange, onSave });
  callbacks.current = { onChange, onSave };

  useEffect(() => {
    const parent = containerRef.current;
    if (!parent) return;
    const view = new EditorView({
      // Not `initialText`: a theme change rebuilds the editor and must keep what was typed
      doc: textRef.current,
      parent,
      extensions: [
        lineNumbers(),
        history(),
        drawSelection(),
        highlightActiveLine(),
        bracketMatching(),
        highlightSelectionMatches(),
        search({ top: true }),
        EditorState.tabSize.of(2),
        indentUnit.of("  "),
        keymap.of([
          {
            key: "Mod-s",
            preventDefault: true,
            run: () => {
              callbacks.current.onSave();
              return true;
            },
          },
          ...searchKeymap,
          ...historyKeymap,
          ...defaultKeymap,
          indentWithTab,
        ]),
        getLanguageExtension(language),
        syntaxHighlighting(theme === "dark" ? DARK_HIGHLIGHT : LIGHT_HIGHLIGHT),
        buildBaseTheme(theme, fontFamily, fontSize),
        EditorView.contentAttributes.of({ "aria-label": label }),
        EditorView.updateListener.of((update) => {
          if (!update.docChanged) return;
          textRef.current = update.state.doc.toString();
          callbacks.current.onChange(textRef.current);
        }),
      ],
    });
    view.focus();
    return () => view.destroy();
  }, [language, label, theme, fontFamily, fontSize]);

  return <div ref={containerRef} className="h-full w-full overflow-hidden" />;
}
