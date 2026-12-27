import { describe, expect, it } from "vitest";
import { appendToDraft, promptKeyAction, promptToSubmit, type PromptKey } from "./promptRules";

function press(key: string, text = "", mods: Partial<PromptKey> = {}, applicationCursorKeys = false) {
  return promptKeyAction(
    { key, shiftKey: false, ctrlKey: false, altKey: false, metaKey: false, isComposing: false, ...mods },
    { text, handoffChars: "/?!", enterSends: true, applicationCursorKeys }
  );
}

const EDIT = { type: "edit" };

describe("promptKeyAction", () => {
  it.each(["/", "?", "!"])("hands %s to the agent only as the first character", (char) => {
    expect(press(char)).toEqual({ type: "handoff", data: char });
    expect(press(char, "why")).toEqual(EDIT);
    expect(press(char, " ")).toEqual(EDIT);
  });

  it("keeps ordinary first characters in the box", () => {
    for (const key of ["a", "1", "@", "#", " "]) expect(press(key)).toEqual(EDIT);
  });

  it("hands navigation keys over only from an empty box", () => {
    expect(press("ArrowUp")).toEqual({ type: "handoff", data: "\x1b[A" });
    expect(press("ArrowDown")).toEqual({ type: "handoff", data: "\x1b[B" });
    expect(press("ArrowUp", "", {}, true)).toEqual({ type: "handoff", data: "\x1bOA" });
    expect(press("ArrowUp", "draft")).toEqual(EDIT);
    expect(press("Tab")).toEqual({ type: "handoff", data: "\t" });
    expect(press("Tab", "draft")).toEqual({ type: "ignore" });
  });

  it("submits with Enter, adds a line with Shift+Enter, and never passes an empty Enter on", () => {
    expect(press("Enter", "hello")).toEqual({ type: "submit" });
    expect(press("Enter", "hello", { shiftKey: true })).toEqual(EDIT);
    expect(press("Enter")).toEqual({ type: "ignore" });
    expect(press("Enter", " \n ")).toEqual({ type: "ignore" });
  });

  it("adds a line with Enter on a phone", () => {
    const enter = { key: "Enter", shiftKey: false, ctrlKey: false, altKey: false, metaKey: false };
    for (const text of ["hello", ""]) {
      expect(
        promptKeyAction(
          { ...enter, isComposing: false },
          { text, handoffChars: "", enterSends: false, applicationCursorKeys: false }
        )
      ).toEqual(EDIT);
    }
  });

  it("sends Esc and Shift+Tab without leaving the box", () => {
    for (const text of ["", "draft"]) {
      expect(press("Escape", text)).toEqual({ type: "send", data: "\x1b" });
      expect(press("[", text, { ctrlKey: true })).toEqual({ type: "send", data: "\x1b" });
      expect(press("Tab", text, { shiftKey: true })).toEqual({ type: "send", data: "\x1b[Z" });
    }
  });

  it("interrupts with Ctrl+C from an empty box, and copies otherwise", () => {
    expect(press("c", "", { ctrlKey: true })).toEqual({ type: "send", data: "\x03" });
    expect(press("c", "draft", { ctrlKey: true })).toEqual(EDIT);
    expect(press("c", "", { metaKey: true })).toEqual(EDIT);
  });

  it("leaves keys to the input method while composing", () => {
    for (const key of ["Enter", "Escape", "ArrowDown"]) {
      expect(press(key, "", { isComposing: true })).toEqual(EDIT);
    }
  });
});

describe("promptToSubmit", () => {
  it("drops the space that keeps a command in the box", () => {
    expect(promptToSubmit(" /compact", "/?!")).toBe("/compact");
    expect(promptToSubmit("  indented code\n", "/?!")).toBe("  indented code");
  });
});

describe("appendToDraft", () => {
  it("separates added text from the draft", () => {
    expect(appendToDraft("", "a.md ")).toBe("a.md ");
    expect(appendToDraft("read", "a.md ")).toBe("read a.md ");
    expect(appendToDraft("read ", "a.md ")).toBe("read a.md ");
  });
});
