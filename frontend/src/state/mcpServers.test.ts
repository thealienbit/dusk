import { describe, expect, it } from "vitest";
import { exposedSecrets, parsePairs, showExactly } from "./mcpServers";

describe("showExactly", () => {
  it("leaves ordinary text readable", () => {
    expect(showExactly("npx some-server")).toBe('"npx some-server"');
  });

  it("shows characters that could hide part of a command", () => {
    expect(showExactly("a\u202eb\u200b\u001b[2K\nc")).toBe('"a\\u202eb\\u200b\\u001b[2K\\nc"');
    expect(showExactly("\u007f")).toBe('"\\u007f"');
  });
});

describe("parsePairs", () => {
  it("splits at the first separator and skips empty lines", () => {
    expect(parsePairs("Authorization: Bearer a:b\n\n X-Team : core ", ":")).toEqual({
      Authorization: "Bearer a:b",
      "X-Team": "core",
    });
    expect(parsePairs("URL=postgres://x?a=b\nEMPTY=", "=")).toEqual({ URL: "postgres://x?a=b", EMPTY: "" });
  });

  it("names the line that is wrong", () => {
    expect(() => parsePairs("A=1\nnonsense", "=")).toThrow("Line 2 must look like NAME=value");
    expect(() => parsePairs(": x", ":")).toThrow("Line 1");
  });
});

describe("exposedSecrets", () => {
  it("finds values that look like secrets, but not ${NAME}", () => {
    expect(exposedSecrets("Authorization: Bearer abc\nX-Api-Key: ${KEY}\nX-Team: core\nToken:", ":")).toEqual([
      "Authorization",
    ]);
  });
});
