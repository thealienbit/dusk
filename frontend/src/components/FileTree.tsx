import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { FileText, Folder, FolderOpen, PenTool } from "lucide-react";
import type { TreeNode } from "../api";

interface FileTreeProps {
  nodes: TreeNode[];
  slug: string;
  activePath: string | null;
  depth?: number;
}

const DEFAULT_OPEN = new Set(["systems", "work", "reference"]);

function containsPath(node: TreeNode, target: string | null): boolean {
  if (!target) return false;
  if (node.path === target) return true;
  return (node.children || []).some((child) => containsPath(child, target));
}

function FolderNode({
  node,
  slug,
  activePath,
  depth,
}: {
  node: TreeNode;
  slug: string;
  activePath: string | null;
  depth: number;
}) {
  const hasActiveDescendant = containsPath(node, activePath);
  const [open, setOpen] = useState(
    (depth === 0 && DEFAULT_OPEN.has(node.name)) || hasActiveDescendant
  );
  const hasChildren = Boolean(node.children && node.children.length > 0);

  useEffect(() => {
    if (hasActiveDescendant) {
      setOpen(true);
    }
  }, [hasActiveDescendant]);

  return (
    <div>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        style={{ paddingLeft: `${depth * 12 + 8}px` }}
        className={`group flex w-full items-center gap-2 rounded-md py-1 pr-2 text-left text-[13px] font-medium transition hover:bg-neutral-200/50 dark:hover:bg-neutral-800/60 ${
          hasActiveDescendant
            ? "text-neutral-950 dark:text-neutral-100"
            : "text-neutral-700 dark:text-neutral-300"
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

      {hasChildren && (
        <div
          className={`grid transition-[grid-template-rows,opacity] duration-150 ease-out ${
            open ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"
          }`}
        >
          <div className="overflow-hidden">
            <FileTree
              nodes={node.children!}
              slug={slug}
              activePath={activePath}
              depth={depth + 1}
            />
          </div>
        </div>
      )}
    </div>
  );
}

function FileItem({
  node,
  slug,
  isActive,
  depth,
}: {
  node: TreeNode;
  slug: string;
  isActive: boolean;
  depth: number;
}) {
  const linkRef = useRef<HTMLAnchorElement>(null);

  useEffect(() => {
    if (isActive && linkRef.current) {
      linkRef.current.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }, [isActive]);

  const label = node.name.replace(/\.excalidraw\.md$/, "").replace(/\.md$/, "");
  const to = `/projects/${encodeURIComponent(slug)}/page/${node.path
    .split("/")
    .map(encodeURIComponent)
    .join("/")}`;

  return (
    <Link
      ref={linkRef}
      to={to}
      title={node.path}
      aria-current={isActive ? "page" : undefined}
      style={{ paddingLeft: `${depth * 12 + 8}px` }}
      className={`relative flex items-center gap-2 rounded-md py-1 pr-2 text-[12.5px] transition ${
        isActive
          ? "bg-neutral-900 text-white font-medium shadow-2xs dark:bg-neutral-100 dark:text-neutral-950"
          : "text-neutral-600 hover:bg-neutral-200/50 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800/60 dark:hover:text-neutral-100"
      }`}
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
}

export function FileTree({ nodes, slug, activePath, depth = 0 }: FileTreeProps) {
  return (
    <div className="space-y-0.5">
      {nodes.map((node) => {
        if (node.kind === "folder") {
          return (
            <FolderNode
              key={node.path}
              node={node}
              slug={slug}
              activePath={activePath}
              depth={depth}
            />
          );
        }

        return (
          <FileItem
            key={node.path}
            node={node}
            slug={slug}
            isActive={activePath === node.path}
            depth={depth}
          />
        );
      })}
    </div>
  );
}
