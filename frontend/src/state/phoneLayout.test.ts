import { describe, expect, it } from "vitest";
import { isPhoneShape } from "./phoneLayout";

describe("isPhoneShape", () => {
  it.each([
    ["a phone held upright", 390, 390, true],
    ["a phone held sideways", 915, 412, true],
    ["an iPad app in Split View", 590, 820, true],
  ])("uses the phone layout for %s", (_, width, screenShortSide, touch) => {
    expect(isPhoneShape({ width, screenShortSide, touch })).toBe(true);
  });

  it.each([
    ["an iPad held upright", 820, 820, true],
    ["an iPad held sideways", 1180, 820, true],
    ["a computer", 1440, 900, false],
    ["a computer with a low screen", 1024, 480, false],
  ])("keeps the wide layout for %s", (_, width, screenShortSide, touch) => {
    expect(isPhoneShape({ width, screenShortSide, touch })).toBe(false);
  });
});
