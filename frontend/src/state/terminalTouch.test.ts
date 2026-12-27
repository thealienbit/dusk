import { describe, expect, it } from "vitest";
import { takeSteps } from "./terminalTouch";

describe("takeSteps", () => {
  it("scrolls whole lines and keeps the rest for the next movement", () => {
    expect(takeSteps(40, 16)).toEqual({ steps: 2, rest: 8 });
    expect(takeSteps(-40, 16)).toEqual({ steps: -2, rest: -8 });
    expect(takeSteps(10, 16)).toEqual({ steps: 0, rest: 10 });
  });
});
