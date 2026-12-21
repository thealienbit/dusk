import { describe, expect, it } from "vitest";
import { agentProfile } from "./agentProfiles";

describe("agentProfile", () => {
  it.each([
    ["claude", "/?!"],
    ["codex", "/?!"],
    ["agy", "/?!"],
    ["opencode", "/!"],
    ["cursor", "/?!"],
  ])("knows the special characters of %s", (preset, chars) => {
    expect(agentProfile(preset, "")?.handoffChars).toBe(chars);
  });

  it("gives an unknown agent a basic box with its own name", () => {
    const profile = agentProfile("newagent", "New Agent");
    expect(profile?.name).toBe("New Agent");
    expect(profile?.handoffChars).toBe("/");
    expect(profile?.quickKeys.map((k) => k.label)).toEqual(["Esc"]);
  });

  it("leaves shells and Neovim without a box", () => {
    expect(agentProfile("shell", "Shell")).toBeNull();
    expect(agentProfile("neovim", "Neovim")).toBeNull();
  });
});
