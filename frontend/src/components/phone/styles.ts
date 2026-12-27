/** Shared looks of the phone screens. Everything a finger taps is about 44 px high. */
export const phoneHeaderBar =
  "flex h-14 shrink-0 items-center border-b border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-950";

export const phoneLabel =
  "px-4 pt-5 pb-1.5 text-[13px] font-medium text-neutral-500 dark:text-neutral-400";

export const phoneGroup =
  "mx-3 divide-y divide-neutral-200 overflow-hidden rounded-xl border border-neutral-200 bg-white dark:divide-neutral-800 dark:border-neutral-800 dark:bg-neutral-900";

export const phoneRow =
  "flex min-h-12 w-full items-center gap-3 px-3.5 py-2 text-left text-base text-neutral-900 active:bg-neutral-100 disabled:opacity-50 dark:text-neutral-100 dark:active:bg-neutral-800";

export const phoneRowIcon = "h-[18px] w-[18px] shrink-0 text-neutral-500 dark:text-neutral-400";

export const phoneHint = "truncate text-[13px] text-neutral-500 dark:text-neutral-400";

export const phoneIconButton =
  "flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-neutral-700 active:bg-neutral-100 dark:text-neutral-200 dark:active:bg-neutral-800";

export const phoneInput =
  "h-12 w-full rounded-xl border border-neutral-300 bg-white px-3.5 text-base focus:border-[#ff9e64] focus:outline-none dark:border-neutral-700 dark:bg-neutral-900";

export const phoneMainButton =
  "inline-flex min-h-11 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-neutral-900 px-4 text-[15px] font-medium text-white disabled:opacity-40 dark:bg-solid dark:text-neutral-950";

export const phoneButton =
  "inline-flex min-h-11 shrink-0 items-center justify-center gap-1.5 rounded-xl border border-neutral-300 bg-white px-4 text-[15px] font-medium text-neutral-900 active:bg-neutral-100 disabled:opacity-40 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-100 dark:active:bg-neutral-800";

/** A native choice list, with room at the left for an icon. */
export const phoneSelect =
  "h-12 w-full appearance-none truncate rounded-xl border border-neutral-200 bg-white pr-10 pl-10 text-base disabled:opacity-50 dark:border-neutral-800 dark:bg-neutral-950";

export const phoneCard =
  "block rounded-xl border border-neutral-200 bg-white px-3.5 py-3 dark:border-neutral-800 dark:bg-neutral-900";

/** The bar with a screen's main buttons, above the tabs. */
export const phoneFooterBar =
  "flex shrink-0 gap-2 border-t border-neutral-200 bg-white px-3 py-2 dark:border-neutral-800 dark:bg-neutral-950";

/** Make a desktop button, field or number large enough for a phone. The desktop does not change. */
export const touchButton =
  "phone:min-h-11 phone:justify-center phone:rounded-xl phone:px-4 phone:text-[15px]";
export const touchField = "phone:min-h-12 phone:rounded-xl phone:px-3.5";
export const touchCheck = "phone:min-h-11 phone:gap-3 phone:text-[15px]";
export const touchCheckbox = "phone:h-5 phone:w-5 phone:shrink-0";
export const touchStat =
  "phone:rounded-xl phone:border phone:border-neutral-200 phone:px-3 phone:py-2.5 phone:dark:border-neutral-800";
