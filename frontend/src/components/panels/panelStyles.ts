/** Shared row and header styles so Docs, Code and Runtime lists look the same. */

export const TREE_INDENT = 14;

export const panelHeader =
  "flex h-8 shrink-0 items-center justify-between gap-2 px-3 text-[11px] font-medium tracking-wider text-neutral-500 uppercase dark:text-neutral-400";

export const panelIconButton =
  "inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-neutral-400 transition hover:bg-neutral-200/70 hover:text-neutral-800 dark:hover:bg-neutral-800 dark:hover:text-neutral-200";

export const panelSelect =
  "min-w-0 flex-1 rounded-md border border-neutral-200 bg-white px-2 py-1 text-neutral-800 focus:border-neutral-400 focus:outline-none disabled:opacity-60 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-200";

export function treeRow({
  active = false,
  cursor = false,
}: {
  active?: boolean;
  cursor?: boolean;
}): string {
  return `flex w-full items-center gap-1.5 rounded-md py-1 pr-2 text-left text-[12.5px] transition ${
    active
      ? "bg-neutral-200/90 font-medium text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
      : "text-neutral-600 hover:bg-neutral-200/50 hover:text-neutral-950 dark:text-neutral-400 dark:hover:bg-neutral-800/60 dark:hover:text-neutral-100"
  } ${cursor ? "ring-1 ring-[#ff9e64] ring-inset" : ""}`;
}
