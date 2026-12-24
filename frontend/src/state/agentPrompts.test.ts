import { describe, expect, it } from "vitest";
import { designAgentPrompt } from "./agentPrompts";

describe("designAgentPrompt", () => {
  it("names the project and the tool that saves the agent", () => {
    const prompt = designAgentPrompt("demo");
    expect(prompt).toContain('project "demo"');
    expect(prompt).toContain('select_project "demo"');
    expect(prompt).toContain("create_background_agent");
  });

  it("is one line, so that no agent submits it early", () => {
    expect(designAgentPrompt("demo")).not.toMatch(/[\r\n]/);
  });
});
