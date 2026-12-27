export interface TextPart {
  text: string;
  match: boolean;
}

/** What a docs search looks for in a line: single words, or one "exact phrase". */
function searchedWords(query: string): string[] {
  const trimmed = query.trim();
  if (trimmed.length > 2 && trimmed.startsWith("/") && trimmed.endsWith("/")) return []; // a pattern
  if (trimmed.length > 1 && trimmed.startsWith('"') && trimmed.endsWith('"')) {
    return [trimmed.slice(1, -1)].filter(Boolean);
  }
  return trimmed.split(/\s+/).filter(Boolean);
}

/** Split a line of a search result so the words searched for can be marked. */
export function splitMatches(line: string, query: string): TextPart[] {
  const words = searchedWords(query);
  if (words.length === 0) return [{ text: line, match: false }];
  const pattern = words
    .sort((a, b) => b.length - a.length)
    .map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
    .join("|");
  // The words are captured, so they are the odd parts
  return line
    .split(new RegExp(`(${pattern})`, "gi"))
    .map((text, index) => ({ text, match: index % 2 === 1 }))
    .filter((part) => part.text);
}
