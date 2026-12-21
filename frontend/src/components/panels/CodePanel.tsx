import { useEffect, useMemo, useRef, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  FileCode2,
  Folder,
  FolderGit2,
  FolderOpen,
  GitBranch,
  RefreshCw,
} from "lucide-react";
import type { RepoTreeEntry, WorktreeInfo } from "../../api";
import { subscribeDuskCommands } from "../../keybindings";
import { useCodeWorkspace, type CodeWorkspace } from "../../state/codeWorkspace";
import { TREE_INDENT, panelIconButton, panelSelect, treeRow } from "./panelStyles";

export function statusBadge(status: string): { label: string; cls: string; nameCls: string } {
  switch (status) {
    case "M":
      return {
        label: "M",
        cls: "text-amber-600 dark:text-amber-400",
        nameCls: "text-amber-700 dark:text-amber-300",
      };
    case "A":
    case "U":
      return {
        label: status,
        cls: "text-emerald-600 dark:text-emerald-400",
        nameCls: "text-emerald-700 dark:text-emerald-300",
      };
    case "D":
      return {
        label: "D",
        cls: "text-rose-600 dark:text-rose-400",
        nameCls: "text-rose-700 line-through dark:text-rose-300",
      };
    case "R":
      return {
        label: "R",
        cls: "text-sky-600 dark:text-sky-400",
        nameCls: "text-sky-700 dark:text-sky-300",
      };
    default:
      return {
        label: status || "•",
        cls: "text-neutral-500 dark:text-neutral-400",
        nameCls: "",
      };
  }
}

function splitPath(path: string): { name: string; dir: string } {
  const idx = path.lastIndexOf("/");
  return idx === -1
    ? { name: path, dir: "" }
    : { name: path.slice(idx + 1), dir: path.slice(0, idx) };
}

function worktreeLabel(wt: WorktreeInfo): string {
  const branch = wt.branch || (wt.detached ? `detached @ ${wt.head || "?"}` : wt.name);
  const running = wt.is_runtime_active ? " · running" : "";
  const head = wt.head ? ` · ${wt.head}` : "";
  return `${branch} (${wt.is_main ? "main" : wt.name})${running}${head}`;
}

interface PanelRow {
  path: string;
  kind: "dir" | "file";
  parentDir: string | null;
}

function flattenTree(
  dir: string,
  entriesByDir: Record<string, RepoTreeEntry[]>,
  expandedDirs: Set<string>,
  parent: string | null = null
): PanelRow[] {
  const rows: PanelRow[] = [];
  for (const entry of entriesByDir[dir] || []) {
    rows.push({ path: entry.path, kind: entry.kind, parentDir: parent });
    if (entry.kind === "dir" && expandedDirs.has(entry.path)) {
      rows.push(...flattenTree(entry.path, entriesByDir, expandedDirs, entry.path));
    }
  }
  return rows;
}

function FolderNodes({
  dir,
  depth,
  code,
  cursor,
}: {
  dir: string;
  depth: number;
  code: CodeWorkspace;
  cursor: string | null;
}) {
  return (
    <ul className="space-y-px">
      {(code.entriesByDir[dir] || []).map((entry) => {
        if (entry.kind === "dir") {
          const open = code.expandedDirs.has(entry.path);
          return (
            <li key={entry.path}>
              <button
                type="button"
                data-code-item={entry.path}
                onClick={() => {
                  code.setCursorPath(entry.path);
                  code.toggleDir(entry.path);
                }}
                aria-expanded={open}
                style={{ paddingLeft: `${depth * TREE_INDENT + 6}px` }}
                className={treeRow({ cursor: cursor === entry.path })}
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
                <span className="min-w-0 flex-1 truncate">{entry.name}</span>
                {code.loadingDirs.has(entry.path) ? (
                  <span className="text-[10px] text-neutral-400">…</span>
                ) : (
                  code.dirtyDirs.has(entry.path) && (
                    <span
                      title="Contains modified files"
                      className="h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500/80"
                    />
                  )
                )}
              </button>
              {open && <FolderNodes dir={entry.path} depth={depth + 1} code={code} cursor={cursor} />}
            </li>
          );
        }
        const active = code.activePath === entry.path;
        const status = code.changeStatusByPath.get(entry.path);
        const badge = status ? statusBadge(status) : null;
        return (
          <li key={entry.path}>
            <button
              type="button"
              data-code-item={entry.path}
              onClick={() => code.openFile(entry.path)}
              aria-current={active ? "true" : undefined}
              title={entry.path}
              style={{ paddingLeft: `${depth * TREE_INDENT + 24}px` }}
              className={treeRow({ active, cursor: cursor === entry.path })}
            >
              <FileCode2 className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
              <span className={`min-w-0 flex-1 truncate ${!active && badge ? badge.nameCls : ""}`}>
                {entry.name}
              </span>
              {badge && (
                <span className={`font-mono text-[10.5px] font-semibold ${badge.cls}`}>
                  {badge.label}
                </span>
              )}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/** A file row with its folder underneath, used by search results and Changes. */
function FileRow({
  path,
  code,
  cursor,
  status,
  meta,
  onOpen,
}: {
  path: string;
  code: CodeWorkspace;
  cursor: string | null;
  status?: string;
  meta?: ReactNode;
  onOpen: () => void;
}) {
  const { name, dir } = splitPath(path);
  const active = code.activePath === path;
  const badge = status ? statusBadge(status) : null;
  return (
    <li>
      <button
        type="button"
        data-code-item={path}
        onClick={onOpen}
        aria-current={active ? "true" : undefined}
        title={path}
        className={`${treeRow({ active, cursor: cursor === path })} pl-2`}
      >
        <FileCode2 className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
        <span className="min-w-0 flex-1">
          <span className={`block truncate ${!active && badge ? badge.nameCls : ""}`}>{name}</span>
          {dir && (
            <span className="block truncate font-mono text-[10px] font-normal text-neutral-400">
              {dir}
            </span>
          )}
        </span>
        {meta}
        {badge && (
          <span className={`w-3 shrink-0 text-right font-mono text-[10.5px] font-semibold ${badge.cls}`}>
            {badge.label}
          </span>
        )}
      </button>
    </li>
  );
}

const emptyText = "px-2 py-6 text-center text-xs leading-relaxed text-neutral-400";

interface CodePanelProps {
  slug: string;
  focused: boolean;
  onDeletedFile: (path: string) => void;
}

/** Side panel content for Code mode: repository and worktree pickers, Explorer and Changes. */
export function CodePanel({ slug, focused, onDeletedFile }: CodePanelProps) {
  const code = useCodeWorkspace();
  const {
    tab,
    filter,
    searchResults,
    changesData,
    activePath,
    cursorPath,
    setCursorPath,
    entriesByDir,
    expandedDirs,
    toggleDir,
    openFile,
    isNeovimMode,
  } = code;
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const searching = filter.trim().length > 0;
  const cursor = focused ? cursorPath : null;
  const changeCount = changesData?.changes.length || 0;

  const openChange = useMemo(
    () => (path: string, status: string) => {
      // Neovim has no diff view here, and opening a deleted file would create an empty one
      if (isNeovimMode && status === "D") {
        setCursorPath(path);
        onDeletedFile(path);
      } else {
        openFile(path, "diff");
      }
    },
    [isNeovimMode, openFile, setCursorPath, onDeletedFile]
  );

  const rows = useMemo<PanelRow[]>(() => {
    const flat = (items: { path: string }[]): PanelRow[] =>
      items.map((item) => ({ path: item.path, kind: "file", parentDir: null }));
    if (searching) return flat(searchResults || []);
    if (tab === "changes") return flat(changesData?.changes || []);
    return flattenTree("", entriesByDir, expandedDirs);
  }, [searching, searchResults, tab, changesData, entriesByDir, expandedDirs]);

  // Keyboard navigation while the side panel has focus
  useEffect(() => {
    if (!focused) return;
    return subscribeDuskCommands((cmd) => {
      if (rows.length === 0) return;
      const found = rows.findIndex((r) => r.path === (cursorPath || activePath));
      const index = Math.max(0, found);
      const row = rows[index];
      if (cmd.type === "tree:move") {
        const next = found === -1 ? 0 : index + cmd.delta;
        setCursorPath(rows[Math.max(0, Math.min(rows.length - 1, next))].path);
      } else if (cmd.type === "scroll:edge") {
        setCursorPath(rows[cmd.edge === "top" ? 0 : rows.length - 1].path);
      } else if (cmd.type === "tree:open") {
        if (row.kind === "dir") {
          if (!expandedDirs.has(row.path)) toggleDir(row.path);
        } else if (!searching && tab === "changes") {
          openChange(row.path, code.changeStatusByPath.get(row.path) || "");
        } else {
          openFile(row.path);
        }
      } else if (cmd.type === "tree:collapse") {
        if (row.kind === "dir" && expandedDirs.has(row.path)) toggleDir(row.path);
        else if (row.parentDir) setCursorPath(row.parentDir);
      }
    });
  }, [
    focused,
    rows,
    cursorPath,
    activePath,
    expandedDirs,
    searching,
    tab,
    toggleDir,
    openFile,
    openChange,
    setCursorPath,
    code.changeStatusByPath,
  ]);

  useEffect(() => {
    if (!cursor) return;
    scrollRef.current
      ?.querySelector<HTMLElement>(`[data-code-item="${CSS.escape(cursor)}"]`)
      ?.scrollIntoView({ block: "nearest" });
  }, [cursor]);

  if (code.repoNames.length === 0) {
    return (
      <p className={emptyText}>
        No repositories linked yet.{" "}
        <Link
          to={`/projects/${encodeURIComponent(slug)}/sources`}
          className="text-neutral-700 underline dark:text-neutral-200"
        >
          Add one in Sources
        </Link>
      </p>
    );
  }

  const tabClass = (selected: boolean) =>
    `inline-flex h-6 items-center gap-1.5 rounded-md px-2 text-[11.5px] font-medium transition ${
      selected
        ? "bg-neutral-200/80 text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
        : "text-neutral-500 hover:bg-neutral-200/40 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-neutral-800/50 dark:hover:text-neutral-100"
    }`;

  return (
    <>
      <div className="shrink-0 space-y-1.5 border-b border-neutral-200/80 px-2.5 py-2 dark:border-neutral-800/80">
        <div className="flex items-center gap-1.5">
          <FolderGit2 className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
          <select
            value={code.selectedRepo}
            onChange={(e) => code.chooseRepo(e.target.value)}
            aria-label="Select source repository"
            className={`${panelSelect} text-xs font-medium`}
          >
            {code.repoNames.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </div>
        {code.worktrees.length > 0 && (
          <div className="flex items-center gap-1.5">
            {code.selectedWorktreeInfo?.is_runtime_active ? (
              <span className="flex h-3.5 w-3.5 shrink-0 items-center justify-center">
                <span
                  title="Running in the local runtime"
                  className="h-2 w-2 rounded-full bg-emerald-500"
                />
              </span>
            ) : (
              <GitBranch className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
            )}
            <select
              value={code.selectedWorktree}
              onChange={(e) => code.chooseWorktree(code.selectedRepo, e.target.value)}
              aria-label="Select git worktree"
              title={code.selectedWorktree || undefined}
              className={`${panelSelect} font-mono text-[11px]`}
            >
              {code.worktrees.map((wt) => (
                <option key={wt.path} value={wt.path}>
                  {worktreeLabel(wt)}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      <div className="flex h-9 shrink-0 items-center gap-0.5 px-2">
        {searching ? (
          <span className="flex-1 px-1 text-[11.5px] text-neutral-500 dark:text-neutral-400">
            {searchResults ? `${searchResults.length} matching files` : "Searching…"}
          </span>
        ) : (
          <div className="flex flex-1 items-center gap-0.5">
            <button
              type="button"
              onClick={() => code.setTab("files")}
              aria-pressed={tab === "files"}
              className={tabClass(tab === "files")}
            >
              Explorer
            </button>
            <button
              type="button"
              onClick={() => code.setTab("changes")}
              aria-pressed={tab === "changes"}
              title="Changes (Space g s)"
              className={tabClass(tab === "changes")}
            >
              Changes
              {changeCount > 0 && (
                <span className="font-mono text-[10px] text-sky-700 dark:text-sky-300">
                  {changeCount}
                </span>
              )}
            </button>
          </div>
        )}
        {!searching && tab === "files" && expandedDirs.size > 0 && (
          <button
            type="button"
            onClick={code.collapseAll}
            title="Collapse all folders"
            aria-label="Collapse all folders"
            className={panelIconButton}
          >
            <ChevronsDownUp className="h-3.5 w-3.5" />
          </button>
        )}
        <button
          type="button"
          onClick={code.refresh}
          title="Refresh repository"
          aria-label="Refresh repository"
          className={panelIconButton}
        >
          <RefreshCw className="h-3.5 w-3.5" />
        </button>
      </div>

      {!searching && tab === "changes" && changesData?.is_git_repo && (
        <div className="flex shrink-0 items-center justify-between gap-2 px-2.5 pb-2 font-mono text-[10px]">
          <div className="inline-flex min-w-0 gap-0.5 rounded-md bg-neutral-200/70 p-0.5 dark:bg-neutral-900">
            {(["HEAD", "tracked"] as const).map((base) => (
              <button
                key={base}
                type="button"
                onClick={() => code.setDiffBase(base)}
                aria-pressed={code.diffBase === base}
                className={`truncate rounded px-1.5 py-0.5 transition ${
                  code.diffBase === base
                    ? "bg-white text-neutral-950 shadow-2xs dark:bg-neutral-800 dark:text-neutral-50"
                    : "text-neutral-500 hover:text-neutral-900 dark:text-neutral-400 dark:hover:text-neutral-100"
                }`}
              >
                vs {base === "HEAD" ? "HEAD" : changesData.tracked_branch || "main"}
              </button>
            ))}
          </div>
          {changeCount > 0 && (
            <span className="shrink-0">
              <span className="text-emerald-600 dark:text-emerald-400">
                +{changesData.total_additions}
              </span>{" "}
              <span className="text-rose-600 dark:text-rose-400">-{changesData.total_deletions}</span>
            </span>
          )}
        </div>
      )}

      <div
        ref={scrollRef}
        data-panel-scroll
        className="min-h-0 flex-1 overflow-y-auto px-1.5 pb-3"
      >
        {code.loadError && (
          <p className="px-2 py-1 text-xs text-rose-600 dark:text-rose-400">{code.loadError}</p>
        )}
        {searching ? (
          searchResults && searchResults.length === 0 ? (
            <p className={emptyText}>No matching files</p>
          ) : (
            <ul className="space-y-px">
              {(searchResults || []).map((match) => (
                <FileRow
                  key={match.path}
                  path={match.path}
                  code={code}
                  cursor={cursor}
                  status={code.changeStatusByPath.get(match.path)}
                  onOpen={() => openFile(match.path)}
                />
              ))}
            </ul>
          )
        ) : tab === "files" ? (
          <FolderNodes dir="" depth={0} code={code} cursor={cursor} />
        ) : !changesData ? null : !changesData.is_git_repo ? (
          <p className={emptyText}>Not a git repository. Use Explorer to browse files.</p>
        ) : changeCount === 0 ? (
          <p className={emptyText}>
            No changes compared to <code className="font-mono">{changesData.base_label}</code>.
          </p>
        ) : (
          <ul className="space-y-px">
            {changesData.changes.map((item) => (
              <FileRow
                key={item.path}
                path={item.path}
                code={code}
                cursor={cursor}
                status={item.status}
                onOpen={() => openChange(item.path, item.status)}
                meta={
                  <span className="shrink-0 space-x-1 font-mono text-[10px] font-normal">
                    {item.additions > 0 && (
                      <span className="text-emerald-600 dark:text-emerald-400">
                        +{item.additions}
                      </span>
                    )}
                    {item.deletions > 0 && (
                      <span className="text-rose-600 dark:text-rose-400">-{item.deletions}</span>
                    )}
                  </span>
                }
              />
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
