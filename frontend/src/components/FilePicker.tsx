import { useEffect, useRef } from "react";
import { FileText } from "lucide-react";

interface FilePickerProps {
  files: string[];
  selected: number;
  loading: boolean;
  /** Rows large enough to tap. */
  large?: boolean;
  onSelect: (path: string) => void;
}

/** Files matching the "@" being typed. The prompt box keeps focus and handles the keys. */
export function FilePicker({ files, selected, loading, large = false, onSelect }: FilePickerProps) {
  const listRef = useRef<HTMLUListElement | null>(null);

  useEffect(() => {
    listRef.current
      ?.querySelector<HTMLElement>('[aria-selected="true"]')
      ?.scrollIntoView({ block: "nearest" });
  }, [selected, files]);

  return (
    <ul
      ref={listRef}
      role="listbox"
      aria-label="Files"
      className="absolute right-2 bottom-full left-2 z-30 mb-1 max-h-60 overflow-y-auto rounded-md border border-neutral-200 bg-white py-1 shadow-lg dark:border-neutral-700 dark:bg-neutral-900"
    >
      {files.length === 0 && (
        <li className="px-2.5 py-1 text-xs text-neutral-400">
          {loading ? "Loading files…" : "No matching files"}
        </li>
      )}
      {files.map((path, index) => {
        const nameStart = path.lastIndexOf("/") + 1;
        return (
          <li
            key={path}
            role="option"
            aria-selected={index === selected}
            // Keep focus in the textbox
            onMouseDown={(e) => {
              e.preventDefault();
              onSelect(path);
            }}
            title={path}
            className={`flex cursor-pointer items-center gap-2 px-2.5 ${large ? "min-h-11 text-[15px]" : "py-1 text-xs"} ${
              index === selected
                ? "bg-neutral-100 dark:bg-neutral-800"
                : "hover:bg-neutral-50 dark:hover:bg-neutral-800/60"
            }`}
          >
            <FileText className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
            <span className="shrink-0 text-neutral-900 dark:text-neutral-100">
              {path.slice(nameStart)}
            </span>
            <span
              className={`truncate font-mono text-neutral-400 ${large ? "text-xs" : "text-[10px]"}`}
            >
              {path.slice(0, nameStart)}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
