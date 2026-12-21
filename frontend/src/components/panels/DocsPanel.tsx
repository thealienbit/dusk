import { useMemo, useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import type { TreeNode } from "../../api";
import { FileTree } from "../FileTree";
import { panelHeader } from "./panelStyles";

const HIDDEN_ROOT_NAMES = new Set(["_meta", "Home.md", "AGENTS.md", "CLAUDE.md", "README.md"]);

interface DocsPanelProps {
  slug: string;
  tree: TreeNode[];
  error: string | null;
  activePath: string | null;
  focused: boolean;
  onFocus: () => void;
}

/** Side panel content for Docs mode: the vault's files. */
export function DocsPanel({ slug, tree, error, activePath, focused, onFocus }: DocsPanelProps) {
  const [showHidden, setShowHidden] = useState(false);
  const hiddenCount = useMemo(
    () => tree.filter((node) => HIDDEN_ROOT_NAMES.has(node.name)).length,
    [tree]
  );
  const nodes = useMemo(
    () => (showHidden ? tree : tree.filter((node) => !HIDDEN_ROOT_NAMES.has(node.name))),
    [tree, showHidden]
  );

  return (
    <>
      <div className={panelHeader}>
        <span>Files</span>
        {hiddenCount > 0 && (
          <button
            type="button"
            onClick={() => setShowHidden((v) => !v)}
            aria-pressed={showHidden}
            title={showHidden ? "Hide vault config files" : `Show ${hiddenCount} hidden files`}
            aria-label={showHidden ? "Hide hidden files" : "Show hidden files"}
            className="inline-flex h-5 items-center gap-1 rounded px-1 font-mono text-[10.5px] text-neutral-400 transition hover:bg-neutral-200/70 hover:text-neutral-800 dark:hover:bg-neutral-800 dark:hover:text-neutral-200"
          >
            {showHidden ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
            {hiddenCount}
          </button>
        )}
      </div>
      <div data-panel-scroll className="min-h-0 flex-1 overflow-y-auto px-1.5 pb-3">
        {error ? (
          <p className="px-2 text-xs text-rose-600 dark:text-rose-400">{error}</p>
        ) : (
          <FileTree
            nodes={nodes}
            slug={slug}
            activePath={activePath}
            focused={focused}
            onFocus={onFocus}
          />
        )}
      </div>
    </>
  );
}
