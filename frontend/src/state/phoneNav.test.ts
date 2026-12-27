import { describe, expect, it } from "vitest";
import { phoneScreen, TAB_ROOTS, type PhoneTab } from "./phoneNav";

describe("phoneScreen", () => {
  it("starts every tab on a screen without a back button", () => {
    for (const tab of Object.keys(TAB_ROOTS) as PhoneTab[]) {
      expect(phoneScreen(TAB_ROOTS[tab])).toMatchObject({ tab, parent: null });
    }
  });

  it.each([
    ["page/systems/overview.md", "docs", "browse/docs"],
    ["search", "docs", "browse/docs"],
    ["code", "code", "browse/code"],
    ["diagrams/Excalidraw/flow.excalidraw.md", "diagrams", "browse/diagrams"],
    ["agent/new", "agent", "agent"],
    ["agent/session", "agent", "agent"],
    ["browse/runtime", "more", "more"],
    ["runtime", "more", "browse/runtime"],
    ["dashboard", "more", "more"],
    ["agents", "more", "more"],
    ["agents/security-review", "more", "agents"],
  ])("goes back from %s", (path, tab, parent) => {
    expect(phoneScreen(path)).toMatchObject({ tab, parent });
  });

  it("tells the agent panel from the autonomous agents page", () => {
    expect(phoneScreen("agent")).toMatchObject({ view: "agent", screen: "list" });
    expect(phoneScreen("agents")).toMatchObject({ view: "page" });
  });

  it("falls back to a list for an address it does not know", () => {
    expect(phoneScreen("browse/other")).toMatchObject({ view: "browse", mode: "docs" });
    expect(phoneScreen("browse/toString")).toMatchObject({ view: "browse", mode: "docs" });
    expect(phoneScreen("agent/other")).toMatchObject({ view: "agent", screen: "list" });
  });
});
