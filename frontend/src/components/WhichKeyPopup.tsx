import { WHICH_KEY_MENUS } from "../keybindings";

interface WhichKeyPopupProps {
  prefix: string | null;
}

export function WhichKeyPopup({ prefix }: WhichKeyPopupProps) {
  if (!prefix) return null;
  const menu = WHICH_KEY_MENUS[prefix];
  if (!menu) return null;

  return (
    <div className="pointer-events-none fixed right-5 bottom-5 z-50 w-72 rounded-xl border border-neutral-200 bg-white/95 p-3 shadow-lg backdrop-blur-sm dark:border-neutral-700/80 dark:bg-neutral-950/95">
      <div className="mb-2 flex items-center justify-between border-b border-neutral-200/80 pb-1.5 dark:border-neutral-800">
        <span className="font-mono text-[11px] font-semibold text-[#d97706] dark:text-[#ff9e64]">
          {menu.title}
        </span>
        <span className="font-mono text-[10px] text-neutral-400">Esc to cancel</span>
      </div>
      <div className="grid grid-cols-2 gap-x-3 gap-y-1">
        {menu.hints.map((h) => (
          <div key={h.key} className="flex items-center gap-2 text-xs">
            <kbd className="inline-flex min-w-[24px] justify-center rounded border border-neutral-200 bg-neutral-100 px-1 py-0.5 font-mono text-[10px] font-semibold text-neutral-800 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200">
              {h.key}
            </kbd>
            <span
              className={`truncate text-[11px] ${
                h.group
                  ? "font-medium text-neutral-900 dark:text-neutral-100"
                  : "text-neutral-600 dark:text-neutral-400"
              }`}
            >
              {h.label}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
