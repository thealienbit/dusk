import type { TreeNode } from "../api";

/** Drawings are vault files that Excalidraw opens, wherever they are in the vault. */
export function isDrawingPath(path: string | null | undefined): boolean {
  return Boolean(path && (path.endsWith(".excalidraw.md") || path.endsWith(".excalidraw")));
}

export function diagramsHref(slug: string, drawing?: string | null): string {
  const base = `/projects/${encodeURIComponent(slug)}/diagrams`;
  return drawing ? `${base}/${drawing.split("/").map(encodeURIComponent).join("/")}` : base;
}

/** Every drawing in the vault tree, sorted by path. */
export function drawingsIn(tree: TreeNode[]): string[] {
  const out: string[] = [];
  const walk = (nodes: TreeNode[]) => {
    for (const node of nodes) {
      if (node.kind === "folder") walk(node.children || []);
      else if (isDrawingPath(node.path)) out.push(node.path);
    }
  };
  walk(tree);
  return out.sort();
}

/** A drawing's name without its folder and extension. */
export function drawingName(path: string): string {
  const file = path.split("/").pop() || path;
  return file.replace(/\.excalidraw(\.md)?$/, "");
}
