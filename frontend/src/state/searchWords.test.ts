import { describe, expect, it } from "vitest";
import { splitMatches } from "./searchWords";

const marked = (line: string, query: string) =>
  splitMatches(line, query)
    .map((part) => (part.match ? `[${part.text}]` : part.text))
    .join("");

describe("splitMatches", () => {
  it("marks every word, whatever its case", () => {
    expect(marked("Use an SSH tunnel. Tunnels drop.", "tunnel ssh")).toBe(
      "Use an [SSH] [tunnel]. [Tunnel]s drop."
    );
  });

  it("marks the longest word first", () => {
    expect(marked("a session", "sess session")).toBe("a [session]");
  });

  it("marks an exact phrase as a whole", () => {
    expect(marked("one phone, two phone layouts", '"phone layout"')).toBe(
      "one phone, two [phone layout]s"
    );
  });

  it("reads special characters as plain text", () => {
    expect(marked("call f(x) or fx", "f(x)")).toBe("call [f(x)] or fx");
  });

  it("marks nothing for a pattern or an empty query", () => {
    expect(marked("abc", "/a.c/")).toBe("abc");
    expect(marked("abc", " ")).toBe("abc");
  });
});
