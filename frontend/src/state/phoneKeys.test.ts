import { describe, expect, it } from "vitest";
import { agentProfile } from "./agentProfiles";
import { phoneKeyData, phoneKeys } from "./phoneKeys";

const labels = (preset: string) =>
  phoneKeys(agentProfile(preset, preset)).main.map((key) => key.label);

describe("phoneKeys", () => {
  it("offers the keys that answer an agent", () => {
    expect(labels("claude")).toEqual(["1", "2", "3", "Esc", "↑", "↓", "⏎"]);
    expect(labels("opencode")).toEqual(["Esc", "↑", "↓", "⏎"]);
  });

  it("offers the keys a shell needs", () => {
    expect(labels("shell")).toEqual(["Esc", "Tab", "^C", "↑", "↓", "⏎"]);
  });

  it("sends the arrow codes the program asked for", () => {
    const up = phoneKeys(null).main.find((key) => key.label === "↑")!;
    const tab = phoneKeys(null).main.find((key) => key.label === "Tab")!;
    expect(phoneKeyData(up, false)).toBe("\x1b[A");
    expect(phoneKeyData(up, true)).toBe("\x1bOA");
    expect(phoneKeyData(tab, true)).toBe("\t");
  });
});
