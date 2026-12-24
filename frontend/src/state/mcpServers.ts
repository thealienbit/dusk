import type { McpServer } from "../api";

/** What a server's status means for the user. A ready server needs no explanation. */
export function explainStatus(server: McpServer): string {
  switch (server.status) {
    case "ready":
      return "";
    case "login needed":
      return "Its login expired. Agents still see its tools, but calls fail until you log in.";
    case "not approved":
      return "Agents get its tools after you approve it.";
    case "changed":
      return "Its settings changed since you approved it, so its tools are off until you approve them.";
    case "missing secret":
      return "Its settings use a secret that is not saved on this computer yet.";
    case "invalid":
      return server.problem;
  }
}

/**
 * Text as it really is, for the user to judge before approving it. The file can come from someone
 * else, and control or right-to-left characters could make it look like something different.
 */
export function showExactly(value: string): string {
  return JSON.stringify(value).replace(
    /[^\x20-\x7e]/g,
    (char) => `\\u${char.charCodeAt(0).toString(16).padStart(4, "0")}`
  );
}

/** Reads one `NAME: value` or `NAME=value` a line. Throws an error that names the wrong line. */
export function parsePairs(text: string, separator: ":" | "="): Record<string, string> {
  const pairs: Record<string, string> = {};
  text.split("\n").forEach((line, index) => {
    if (!line.trim()) return;
    const at = line.indexOf(separator);
    const name = line.slice(0, Math.max(at, 0)).trim();
    if (!name) {
      const example = separator === ":" ? "Name: value" : "NAME=value";
      throw new Error(`Line ${index + 1} must look like ${example}`);
    }
    pairs[name] = line.slice(at + 1).trim();
  });
  return pairs;
}

/** The names whose value looks like a secret written out, which would be shared through git. */
export function exposedSecrets(text: string, separator: ":" | "="): string[] {
  return text
    .split("\n")
    .map((line) => {
      const at = line.indexOf(separator);
      return at < 0 ? ["", ""] : [line.slice(0, at).trim(), line.slice(at + 1).trim()];
    })
    .filter(([name, value]) => /auth|token|key|secret|password/i.test(name) && value && !value.includes("${"))
    .map(([name]) => name);
}
