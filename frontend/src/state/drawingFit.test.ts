import { describe, expect, it } from "vitest";
import { fitDrawing } from "./drawingFit";

/** Where the drawing's edges land on the screen. */
function shown(bounds: [number, number, number, number], width: number, height: number) {
  const { scrollX, scrollY, zoom } = fitDrawing(bounds, width, height);
  const [left, top, right, bottom] = bounds;
  return [
    (left + scrollX) * zoom,
    (top + scrollY) * zoom,
    (right + scrollX) * zoom,
    (bottom + scrollY) * zoom,
  ].map(Math.round);
}

describe("fitDrawing", () => {
  it("shows a whole drawing in the middle", () => {
    expect(shown([-500, 100, 1500, 1100], 424, 800)).toEqual([12, 300, 412, 500]);
  });

  it("does not enlarge a small drawing", () => {
    expect(fitDrawing([0, 0, 100, 50], 390, 670).zoom).toBe(1);
    expect(shown([0, 0, 100, 50], 390, 670)).toEqual([145, 310, 245, 360]);
  });

  it("starts at the top left when the smallest zoom is not enough", () => {
    const [left, top, right, bottom] = shown([200, -300, 6665, 10000], 390, 670);
    expect([left, top]).toEqual([12, 12]);
    expect(right).toBeGreaterThan(390);
    expect(bottom).toBeGreaterThan(670);
  });

  it("still centres the side that does fit", () => {
    const [left, top, , bottom] = shown([0, 0, 6000, 1000], 390, 670);
    expect(left).toBe(12);
    expect(top).toBe(670 - bottom);
  });
});
