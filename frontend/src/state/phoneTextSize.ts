/** The terminal text size of this phone. Kept in the browser, because the setting on the server is
 * for the larger screen of a computer. */
export const PHONE_TEXT_SIZES = [
  { id: "small", label: "Small", pixels: 10 },
  { id: "medium", label: "Medium", pixels: 12 }, // about 50 characters on a line
  { id: "large", label: "Large", pixels: 14 },
] as const;

export type PhoneTextSize = (typeof PHONE_TEXT_SIZES)[number]["id"];

const STORAGE_KEY = "dusk.phone.terminal-text";

export function savedPhoneTextSize(): PhoneTextSize {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    return PHONE_TEXT_SIZES.find((size) => size.id === saved)?.id ?? "medium";
  } catch {
    return "medium";
  }
}

export function savePhoneTextSize(size: PhoneTextSize) {
  try {
    window.localStorage.setItem(STORAGE_KEY, size);
  } catch {
    // private browsing: the phone keeps the usual size
  }
}

export function phoneTextPixels(): number {
  const saved = savedPhoneTextSize();
  return PHONE_TEXT_SIZES.find((size) => size.id === saved)!.pixels;
}
