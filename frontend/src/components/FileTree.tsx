import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ChevronDown,
  ChevronRight,
  FileText,
  Folder,
  FolderOpen,
  PenTool,
} from "lucide-react";
import type { TreeNode } from "../api";
import { subscribeDuskCommands } from "../keybindings";
import { usePagePreload } from "../state/pagePreload";
import { TREE_INDENT, treeRow } from "./panels/panelStyles";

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
  const preload = usePagePreload(slug);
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
    <div ref={containerRef} className="space-y-px">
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
              style={{ paddingLeft: `${depth * TREE_INDENT + 6}px` }}
              className={`${treeRow({ cursor: isCursor })} ${
                hasActiveDescendant ? "!text-neutral-950 dark:!text-neutral-100" : ""
              }`}
            >
              {open ? (
                <ChevronDown className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
              )}
              {open ? (
                <FolderOpen className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-neutral-400" />
              ) : (
                <Folder className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-neutral-400" />
              )}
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
            onMouseEnter={() => preload.hover(node.path)}
            onMouseLeave={() => preload.hover(null)}
            title={node.path}
            aria-current={isActive ? "page" : undefined}
            style={{ paddingLeft: `${depth * TREE_INDENT + 24}px` }}
            className={treeRow({ active: isActive, cursor: isCursor })}
          >
            {node.kind === "excalidraw" ? (
              <PenTool className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
            ) : (
              <FileText className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
            )}
            <span className="truncate">{label}</span>
          </Link>
        );
      })}
    </div>
  );
}
