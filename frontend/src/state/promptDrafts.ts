import { useCallback, useState } from "react";

/** Unsent prompts by terminal, kept here so leaving the screen does not lose them. */
let savedDrafts: Readonly<Record<string, string>> = {};

export function usePromptDrafts() {
  const [drafts, setDrafts] = useState(savedDrafts);
  const updateDraft = useCallback((terminalId: string, update: (draft: string) => string) => {
    savedDrafts = { ...savedDrafts, [terminalId]: update(savedDrafts[terminalId] ?? "") };
    setDrafts(savedDrafts);
  }, []);
  return { drafts, updateDraft };
}
