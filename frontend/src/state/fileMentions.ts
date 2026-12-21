export interface FileMention {
  /** Where the "@" is. */
  start: number;
  query: string;
}

/** The "@" mention being typed at the caret. An "@" inside a word, as in an email, is not one. */
export function mentionAt(text: string, caret: number): FileMention | null {
  const match = /(?:^|\s)@([^\s@]*)$/.exec(text.slice(0, caret));
  return match ? { start: caret - match[1].length - 1, query: match[1] } : null;
}

/** Replace the mention with a file path. Returns the new text and caret position. */
export function insertMention(
  text: string,
  mention: FileMention,
  path: string
): { text: string; caret: number } {
  const quoted = /\s/.test(path) ? `@"${path}"` : `@${path}`;
  const before = text.slice(0, mention.start) + quoted;
  const after = text.slice(mention.start + 1 + mention.query.length);
  const separated = /^\s/.test(after) ? after : ` ${after}`;
  return { text: before + separated, caret: before.length + 1 };
}

/** Files matching a query: name prefix first, then anywhere in the name, then in the path. */
export function rankFiles(paths: string[], query: string, limit = 50): string[] {
  const q = query.toLowerCase();
  const groups: string[][] = [[], [], []];
  for (const path of paths) {
    const lower = path.toLowerCase();
    const name = lower.slice(lower.lastIndexOf("/") + 1);
    if (name.startsWith(q)) groups[0].push(path);
    else if (name.includes(q)) groups[1].push(path);
    else if (lower.includes(q)) groups[2].push(path);
  }
  for (const group of groups) group.sort((a, b) => a.length - b.length || (a < b ? -1 : 1));
  return groups.flat().slice(0, limit);
}
