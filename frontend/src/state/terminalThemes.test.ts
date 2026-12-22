import { describe, expect, it } from "vitest";
import { TERMINAL_THEMES, oscColor } from "./terminalThemes";

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const c = parseInt(hex.slice(at, at + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [low, high] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (high + 0.05) / (low + 0.05);
}

describe("terminal themes", () => {
  it.each(["dim", "dark"] as const)("%s is easy to read without being glaring", (name) => {
    const { background, cursorAccent, selectionBackground, black, brightBlack, ...text } =
      TERMINAL_THEMES[name];
    expect(cursorAccent).toBe(background);
    expect(selectionBackground).toMatch(/^rgba/);
    expect(black).not.toBe(background);
    expect(contrast(brightBlack, background)).toBeGreaterThan(4);
    for (const color of Object.values(text)) {
      expect(contrast(color, background)).toBeGreaterThan(5);
      expect(contrast(color, background)).toBeLessThan(12);
    }
  });

  it("reports colours the way terminals do", () => {
    expect(oscColor("#1b1b1d")).toBe("rgb:1b1b/1b1b/1d1d");
  });
});
