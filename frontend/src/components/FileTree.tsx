import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { FileText, Folder, FolderOpen, PenTool } from "lucide-react";
import type { TreeNode } from "../api";
import { subscribeDuskCommands } from "../keybindings";

interface FileTreeProps {
  nodes: TreeNode[];
  slug: string;
  activePath: string | null;
  focused?: boolean;
  onFocus?: () => void;
}

const DEFAULT_OPEN = new Set(["systems", "work", "reference"]);

function containsPath(node: TreeNode, target: string | null): boolean {
  if (!target) return false;
  if (node.path === target) return true;
  return (node.children || []).some((child) => containsPath(child, target));
}

function collectDefaultOpen(nodes: TreeNode[], activePath: string | null, depth = 0): Set<string> {
  const open = new Set<string>();
  for (const node of nodes) {
    if (node.kind === "folder") {
      const hasActive = containsPath(node, activePath);
      if ((depth === 0 && DEFAULT_OPEN.has(node.name)) || hasActive) {
        open.add(node.path);
      }
      if (node.children) {
        for (const p of collectDefaultOpen(node.children, activePath, depth + 1)) {
          open.add(p);
        }
      }
    }
  }
  return open;
}

interface FlatRow {
  node: TreeNode;
  depth: number;
  parentPath: string | null;
}

function flattenVisible(
  nodes: TreeNode[],
  openFolders: Set<string>,
  depth = 0,
  parentPath: string | null = null
): FlatRow[] {
  const rows: FlatRow[] = [];
  for (const node of nodes) {
    rows.push({ node, depth, parentPath });
    if (node.kind === "folder" && openFolders.has(node.path) && node.children?.length) {
      rows.push(...flattenVisible(node.children, openFolders, depth + 1, node.path));
    }
  }
  return rows;
}

export function FileTree({
  nodes,
  slug,
  activePath,
  focused = false,
  onFocus,
}: FileTreeProps) {
  const navigate = useNavigate();
  const [openFolders, setOpenFolders] = useState<Set<string>>(() =>
    collectDefaultOpen(nodes, activePath)
  );
  const [cursorPath, setCursorPath] = useState<string | null>(activePath);
  const containerRef = useRef<HTMLDivElement | null>(null);

  // Auto-expand ancestors whenever activePath or top-level nodes load
  useEffect(() => {
    setOpenFolders((prev) => {
      const next = new Set(prev);
      for (const p of collectDefaultOpen(nodes, activePath)) {
        next.add(p);
      }
      return next;
    });
    if (activePath) {
      setCursorPath(activePath);
    }
  }, [nodes, activePath]);

  const rows = useMemo(
    () => flattenVisible(nodes, openFolders),
    [nodes, openFolders]
  );

  // Keep cursor valid if tree changes
  useEffect(() => {
    if (rows.length === 0) return;
    if (!cursorPath || !rows.some((r) => r.node.path === cursorPath)) {
      setCursorPath(activePath && rows.some((r) => r.node.path === activePath) ? activePath : rows[0].node.path);
    }
  }, [rows, cursorPath, activePath]);

  // Scroll active/cursor row into view smoothly
  useEffect(() => {
    const target = focused ? cursorPath : activePath;
    if (!target || !containerRef.current) return;
    const el = containerRef.current.querySelector<HTMLElement>(
      `[data-tree-path="${CSS.escape(target)}"]`
    );
    el?.scrollIntoView({ block: "nearest" });
  }, [cursorPath, activePath, focused]);

  const toggleFolder = useCallback((path: string) => {
    setOpenFolders((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  }, []);

  const openPage = useCallback(
    (path: string) => {
      const encoded = path.split("/").map(encodeURIComponent).join("/");
      navigate(`/projects/${encodeURIComponent(slug)}/page/${encoded}`);
    },
    [navigate, slug]
  );

  // Keyboard navigation when sidebar pane has focus
  useEffect(() => {
    if (!focused) return;
    return subscribeDuskCommands((cmd) => {
      if (rows.length === 0) return;
      const curIdx = Math.max(
        0,
        rows.findIndex((r) => r.node.path === cursorPath)
      );

      if (cmd.type === "tree:move") {
        const nextIdx = Math.max(0, Math.min(rows.length - 1, curIdx + cmd.delta));
        setCursorPath(rows[nextIdx].node.path);
        return;
      }
      if (cmd.type === "scroll:edge") {
        const nextIdx = cmd.edge === "top" ? 0 : rows.length - 1;
        setCursorPath(rows[nextIdx].node.path);
        return;
      }
      if (cmd.type === "tree:open") {
        const row = rows[curIdx];
        if (!row) return;
        if (row.node.kind === "folder") {
          setOpenFolders((prev) => new Set(prev).add(row.node.path));
        } else {
          openPage(row.node.path);
        }
        return;
      }
      if (cmd.type === "tree:collapse") {
        const row = rows[curIdx];
        if (!row) return;
        if (row.node.kind === "folder" && openFolders.has(row.node.path)) {
          setOpenFolders((prev) => {
            const next = new Set(prev);
            next.delete(row.node.path);
            return next;
          });
        } else if (row.parentPath) {
          setCursorPath(row.parentPath);
        }
      }
    });
  }, [focused, rows, cursorPath, openFolders, openPage]);

  return (
    <div ref={containerRef} className="space-y-0.5">
      {rows.map(({ node, depth }) => {
        const isCursor = focused && cursorPath === node.path;
        if (node.kind === "folder") {
          const open = openFolders.has(node.path);
          const hasActiveDescendant = containsPath(node, activePath);
          return (
            <button
              key={node.path}
              type="button"
              data-tree-path={node.path}
              onClick={() => {
                onFocus?.();
                setCursorPath(node.path);
                toggleFolder(node.path);
              }}
              aria-expanded={open}
              style={{ paddingLeft: `${depth * 12 + 8}px` }}
              className={`group flex w-full items-center gap-2 rounded-md py-1 pr-2 text-left text-[13px] font-medium transition hover:bg-neutral-200/50 dark:hover:bg-neutral-800/60 ${
                hasActiveDescendant
                  ? "text-neutral-950 dark:text-neutral-100"
                  : "text-neutral-700 dark:text-neutral-300"
              } ${
                isCursor
                  ? "bg-neutral-200/80 ring-1 ring-[#ff9e64]/80 dark:bg-neutral-800"
                  : ""
              }`}
            >
              <span className="relative h-3.5 w-3.5 shrink-0">
                <Folder
                  className={`absolute inset-0 h-3.5 w-3.5 text-neutral-400 transition-all duration-150 ease-out group-hover:text-neutral-600 dark:group-hover:text-neutral-300 ${
                    open ? "scale-75 opacity-0" : "scale-100 opacity-100"
                  }`}
                />
                <FolderOpen
                  className={`absolute inset-0 h-3.5 w-3.5 text-neutral-600 transition-all duration-150 ease-out dark:text-neutral-300 ${
                    open ? "scale-100 opacity-100" : "scale-75 opacity-0"
                  }`}
                />
              </span>
              <span className="truncate">{node.name}</span>
            </button>
          );
        }

        const isActive = activePath === node.path;
        const label = node.name.replace(/\.excalidraw\.md$/, "").replace(/\.md$/, "");
        const to = `/projects/${encodeURIComponent(slug)}/page/${node.path
          .split("/")
          .map(encodeURIComponent)
          .join("/")}`;

        return (
          <Link
            key={node.path}
            to={to}
            data-tree-path={node.path}
            onClick={() => {
              onFocus?.();
              setCursorPath(node.path);
            }}
            title={node.path}
            aria-current={isActive ? "page" : undefined}
            style={{ paddingLeft: `${depth * 12 + 8}px` }}
            className={`relative flex items-center gap-2 rounded-md py-1 pr-2 text-[12.5px] transition ${
              isActive
                ? "bg-neutral-900 font-medium text-white shadow-2xs dark:bg-neutral-100 dark:text-neutral-950"
                : "text-neutral-600 hover:bg-neutral-200/50 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800/60 dark:hover:text-neutral-100"
            } ${isCursor ? "ring-1 ring-[#ff9e64]" : ""}`}
          >
            {node.kind === "excalidraw" ? (
              <PenTool
                className={`h-3.5 w-3.5 shrink-0 ${
                  isActive ? "text-neutral-200 dark:text-neutral-700" : "text-neutral-400"
                }`}
              />
            ) : (
              <FileText
                className={`h-3.5 w-3.5 shrink-0 ${
                  isActive ? "text-neutral-200 dark:text-neutral-700" : "text-neutral-400"
                }`}
              />
            )}
            <span className="truncate">{label}</span>
          </Link>
        );
      })}
    </div>
  );
}
