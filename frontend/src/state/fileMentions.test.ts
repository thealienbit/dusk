import { describe, expect, it } from "vitest";
import { insertMention, mentionAt, rankFiles } from "./fileMentions";

describe("mentionAt", () => {
  it("finds the mention at the caret", () => {
    expect(mentionAt("@", 1)).toEqual({ start: 0, query: "" });
    expect(mentionAt("see @src/ap", 11)).toEqual({ start: 4, query: "src/ap" });
    expect(mentionAt("a\n@x", 4)).toEqual({ start: 2, query: "x" });
    expect(mentionAt("see @abc more", 6)).toEqual({ start: 4, query: "a" });
  });

  it("ignores emails and finished mentions", () => {
    expect(mentionAt("me@example.com", 14)).toBeNull();
    expect(mentionAt("see @src/app.py ", 16)).toBeNull();
    expect(mentionAt("plain", 5)).toBeNull();
  });
});

describe("insertMention", () => {
  it("replaces the query and leaves the caret after the path", () => {
    expect(insertMention("see @ap", { start: 4, query: "ap" }, "src/app.py")).toEqual({
      text: "see @src/app.py ",
      caret: 16,
    });
    expect(insertMention("see @ap now", { start: 4, query: "ap" }, "src/app.py")).toEqual({
      text: "see @src/app.py now",
      caret: 16,
    });
  });

  it("quotes paths with spaces", () => {
    expect(insertMention("@n", { start: 0, query: "n" }, "my notes.md").text).toBe('@"my notes.md" ');
  });
});

describe("rankFiles", () => {
  const files = ["docs/app-guide.md", "src/app.py", "src/my_app.py", "app/index.ts", "README.md"];

  it("prefers file names over folders, and short paths", () => {
    expect(rankFiles(files, "app")).toEqual([
      "src/app.py",
      "docs/app-guide.md",
      "src/my_app.py",
      "app/index.ts",
    ]);
    expect(rankFiles(files, "SRC/APP")).toEqual(["src/app.py"]);
    expect(rankFiles(files, "zzz")).toEqual([]);
  });

  it("limits the list and leaves the input unchanged", () => {
    const before = [...files];
    expect(rankFiles(files, "", 2)).toHaveLength(2);
    expect(files).toEqual(before);
  });
});
