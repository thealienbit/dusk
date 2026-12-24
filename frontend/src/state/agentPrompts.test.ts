import { describe, expect, it } from "vitest";
import { designAgentPrompt, setupPrompt } from "./agentPrompts";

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

describe("setupPrompt", () => {
  it("names the project and asks for the setup steps", () => {
    const prompt = setupPrompt("demo", "Demo shop");
    expect(prompt).toContain('project "Demo shop"');
    expect(prompt).toContain('select_project("demo")');
    expect(prompt).toContain('dusk_guide(topic="setup")');
  });

  it("is one line, so that a shell tab does not run it", () => {
    expect(setupPrompt("demo", "Demo shop")).not.toMatch(/[\r\n]/);
  });
});
