import { useEffect } from "react";
import { Keyboard, X } from "lucide-react";
import { KEYBINDING_DOCS } from "../keybindings";

interface KeybindingsModalProps {
  onClose: () => void;
}

export function KeybindingsModal({ onClose }: KeybindingsModalProps) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" || e.key === "?") {
        e.preventDefault();
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [onClose]);

  return (
    <div
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-xs"
    >
      <div className="flex max-h-[84vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-neutral-200 bg-white shadow-2xl dark:border-neutral-800 dark:bg-neutral-950">
        <div className="flex items-center justify-between border-b border-neutral-200 px-5 py-3.5 dark:border-neutral-800">
          <div className="flex items-center gap-2">
            <Keyboard className="h-4 w-4 text-[#d97706] dark:text-[#ff9e64]" />
            <h2 className="text-sm font-semibold text-neutral-950 dark:text-neutral-50">
              Keyboard Shortcuts
            </h2>
            <span className="rounded bg-neutral-100 px-1.5 py-0.5 font-mono text-[10px] text-neutral-500 dark:bg-neutral-900 dark:text-neutral-400">
              Neovim + tmux style
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close shortcuts"
            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-neutral-500 transition hover:bg-neutral-100 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="grid grid-cols-1 gap-6 overflow-y-auto p-5 md:grid-cols-2">
          {KEYBINDING_DOCS.map((section) => (
            <div key={section.title} className="space-y-2">
              <h3 className="text-[11px] font-semibold tracking-wider text-neutral-400 uppercase">
                {section.title}
              </h3>
              <div className="divide-y divide-neutral-100 rounded-xl border border-neutral-200/80 dark:divide-neutral-800/70 dark:border-neutral-800">
                {section.items.map((item) => (
                  <div
                    key={item.keys}
                    className="flex items-center justify-between gap-3 px-3 py-2 text-xs"
                  >
                    <span className="text-neutral-600 dark:text-neutral-300">{item.desc}</span>
                    <kbd className="shrink-0 rounded border border-neutral-200 bg-neutral-50 px-1.5 py-0.5 font-mono text-[10.5px] font-medium text-neutral-800 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200">
                      {item.keys}
                    </kbd>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>

        <div className="flex items-center justify-between border-t border-neutral-200 bg-neutral-50/70 px-5 py-2.5 text-[11px] text-neutral-500 dark:border-neutral-800 dark:bg-neutral-900/50 dark:text-neutral-400">
          <span>
            Tip: Inside the Agent Terminal, <kbd className="font-mono">Ctrl+b</kbd> stays free for
            your CLI/tmux — use <kbd className="font-mono">Alt+h/l</kbd> to jump panes.
          </span>
          <span className="font-mono">Esc / ? to close</span>
        </div>
      </div>
    </div>
  );
}
