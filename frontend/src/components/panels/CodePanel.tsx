import { useEffect, useMemo, useRef, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  FileCode2,
  Folder,
  FolderOpen,
  RefreshCw,
} from "lucide-react";
import type { RepoTreeEntry } from "../../api";
import { subscribeDuskCommands } from "../../keybindings";
import {
  useCodeWorkspace,
  type CodePanelTab,
  type CodeWorkspace,
  type DiffBase,
} from "../../state/codeWorkspace";
import { splitPath } from "../../state/paths";
import { usePhoneLayout } from "../../state/phoneLayout";
import { PhoneSegments } from "../phone/PhoneSegments";
import { phoneIconButton } from "../phone/styles";
import { panelIconButton, treeIcon, treeIndent, treeRow } from "./panelStyles";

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
                style={treeIndent(depth, "folder")}
                className={treeRow({ cursor: cursor === entry.path })}
              >
                {open ? (
                  <ChevronDown className={`${treeIcon} text-neutral-400`} />
                ) : (
                  <ChevronRight className={`${treeIcon} text-neutral-400`} />
                )}
                {open ? (
                  <FolderOpen className={`${treeIcon} text-neutral-500 dark:text-neutral-400`} />
                ) : (
                  <Folder className={`${treeIcon} text-neutral-500 dark:text-neutral-400`} />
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
              style={treeIndent(depth, "file")}
              className={treeRow({ active, cursor: cursor === entry.path })}
            >
              <FileCode2 className={`${treeIcon} text-neutral-400`} />
              <span className={`min-w-0 flex-1 truncate ${!active && badge ? badge.nameCls : ""}`}>
                {entry.name}
              </span>
              {badge && (
                <span className={`font-mono text-[10.5px] font-semibold phone:text-[13px] ${badge.cls}`}>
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
  const { name, folder } = splitPath(path);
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
        <FileCode2 className={`${treeIcon} text-neutral-400`} />
        <span className="min-w-0 flex-1">
          <span className={`block truncate ${!active && badge ? badge.nameCls : ""}`}>{name}</span>
          {folder && (
            <span className="block truncate font-mono text-[10px] font-normal text-neutral-400 phone:text-[13px]">
              {folder}
            </span>
          )}
        </span>
        {meta}
        {badge && (
          <span className={`w-3 shrink-0 text-right font-mono text-[10.5px] font-semibold phone:text-[13px] ${badge.cls}`}>
            {badge.label}
          </span>
        )}
      </button>
    </li>
  );
}

const emptyText =
  "px-2 py-6 text-center text-xs leading-relaxed text-neutral-400 phone:text-sm";

interface CodePanelProps {
  slug: string;
  focused: boolean;
}

/** Side panel content for Code mode with CodeMirror: Explorer and Changes. */
export function CodePanel({ slug, focused }: CodePanelProps) {
  const code = useCodeWorkspace();
  const phone = usePhoneLayout();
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
  } = code;
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const searching = filter.trim().length > 0;
  const cursor = focused ? cursorPath : null;
  const changeCount = changesData?.changes.length || 0;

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
          openFile(row.path, "diff");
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
    setCursorPath,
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

  const iconButton = phone ? `${phoneIconButton} !text-neutral-400` : panelIconButton;
  const iconSize = phone ? "h-5 w-5" : "h-3.5 w-3.5";
  const count = changeCount > 0 && (
    <span className="font-mono text-[10px] text-sky-700 phone:text-[13px] dark:text-sky-300">
      {changeCount}
    </span>
  );

  return (
    <>
      <div className="flex h-9 shrink-0 items-center gap-0.5 px-2 phone:h-auto phone:py-2 phone:pr-1 phone:pl-3">
        {searching ? (
          <span className="flex-1 px-1 text-[11.5px] text-neutral-500 phone:text-[13px] dark:text-neutral-400">
            {searchResults ? `${searchResults.length} matching files` : "Searching…"}
          </span>
        ) : phone ? (
          <PhoneSegments<CodePanelTab>
            label="Show"
            options={[
              { id: "files", label: "Files" },
              { id: "changes", label: <>Changes {count}</> },
            ]}
            value={tab}
            onChange={code.setTab}
          />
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
              {count}
            </button>
          </div>
        )}
        {!searching && tab === "files" && expandedDirs.size > 0 && (
          <button
            type="button"
            onClick={code.collapseAll}
            title="Collapse all folders"
            aria-label="Collapse all folders"
            className={iconButton}
          >
            <ChevronsDownUp className={iconSize} />
          </button>
        )}
        <button
          type="button"
          onClick={code.refresh}
          title="Refresh repository"
          aria-label="Refresh repository"
          className={iconButton}
        >
          <RefreshCw className={iconSize} />
        </button>
      </div>

      {!searching && tab === "changes" && changesData?.is_git_repo && (
        <div className="flex shrink-0 items-center justify-between gap-2 px-2.5 pb-2 font-mono text-[10px] phone:px-4 phone:pb-0 phone:text-[13px]">
          {phone ? (
            <label className="relative flex h-11 min-w-0 items-center gap-1 font-sans text-neutral-500 dark:text-neutral-400">
              <span className="shrink-0 text-[15px]">Compared to</span>
              <select
                value={code.diffBase}
                onChange={(e) => code.setDiffBase(e.target.value as DiffBase)}
                className="h-11 min-w-0 appearance-none truncate bg-transparent pr-6 font-medium text-neutral-900 focus:outline-none dark:text-neutral-100"
              >
                <option value="HEAD">HEAD</option>
                <option value="tracked">{changesData.tracked_branch || "main"}</option>
              </select>
              <ChevronDown className="pointer-events-none absolute right-0 h-4 w-4" />
            </label>
          ) : (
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
          )}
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
                onOpen={() => openFile(item.path, "diff")}
                meta={
                  <span className="shrink-0 space-x-1 font-mono text-[10px] font-normal phone:text-[13px]">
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
