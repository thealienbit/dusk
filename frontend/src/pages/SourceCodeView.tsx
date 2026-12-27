import { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowDown,
  ArrowUp,
  Check,
  Columns2,
  Copy,
  FileCode2,
  FolderGit2,
  RotateCw,
  Rows2,
  WrapText,
} from "lucide-react";
import { api, type RepoDiffData, type RepoFileData, type TerminalSessionInfo } from "../api";
import type { CodeViewerHandle } from "../components/CodeMirrorViewer";
import { EditorError } from "../components/EditorError";
import type { XtermHandle } from "../components/XtermPane";
import { statusBadge } from "../components/panels/CodePanel";
import { PhoneAskButton } from "../components/phone/PhoneAskButton";
import { PhoneSegments } from "../components/phone/PhoneSegments";
import { phoneButton, phoneIconButton } from "../components/phone/styles";
import { PhoneHeaderActions, TopBarActions, TopBarLocation } from "../components/shell/TopBar";
import { subscribeDuskCommands } from "../keybindings";
import { useSettings } from "../settings";
import { useCodeWorkspace, type CodeViewMode } from "../state/codeWorkspace";
import { usePhoneLayout } from "../state/phoneLayout";
import { useTheme } from "../theme";
import { useProjectHistory } from "./ProjectLayout";

const CodeMirrorViewer = lazy(() => import("../components/CodeMirrorViewer"));
const XtermPane = lazy(() => import("../components/XtermPane"));

const barButton =
  "inline-flex h-6 items-center gap-1 rounded-md border border-neutral-200 bg-white px-2 text-[11px] font-medium text-neutral-600 transition hover:border-neutral-300 hover:text-neutral-900 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:border-neutral-700 dark:hover:text-neutral-100";

function Notice({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-full flex-1 items-center justify-center text-xs text-neutral-400">
      {children}
    </div>
  );
}

/** Code mode's main area. The top bar and side panel choose what it shows. */
export function SourceCodeView() {
  const { slug = "" } = useParams();
  const { settings, loading: settingsLoading } = useSettings();
  const code = useCodeWorkspace();
  const phone = usePhoneLayout();

  if (code.repoNames.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
        <FolderGit2 className="h-8 w-8 text-neutral-300 dark:text-neutral-700" />
        <h2 className="mt-3 text-sm font-semibold text-neutral-900 dark:text-neutral-100">
          No source repositories linked yet
        </h2>
        <p className="mt-1 max-w-sm text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
          Link a local git repository to this project to browse and edit its source files here.
        </p>
        <Link
          to={`/projects/${encodeURIComponent(slug)}/sources`}
          className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-neutral-800 dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover"
        >
          Manage Sources
        </Link>
      </div>
    );
  }

  if (settingsLoading || !code.ready) return <Notice>Loading…</Notice>;
  if (phone) return <FileView slug={slug} />;
  switch (settings.editor.code_editor) {
    case "neovim":
      return <NeovimView slug={slug} />;
    case "vscode":
      return null; // VSCodeHost, which stays loaded while other pages are open
    default:
      return <FileView slug={slug} />;
  }
}

/** The open file in the shared top bar, after the repository and worktree. */
function CodeLocation({ children }: { children?: React.ReactNode }) {
  const { activePath, activeChange } = useCodeWorkspace();
  const [copied, setCopied] = useState(false);

  const copyPath = () => {
    if (!activePath) return;
    navigator.clipboard?.writeText(activePath).catch(() => {});
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1400);
  };

  return (
    <TopBarLocation>
      <span
        title={activePath || undefined}
        className="truncate font-mono text-xs text-neutral-700 dark:text-neutral-300"
      >
        {activePath}
      </span>
      {activeChange && (
        <span
          className={`shrink-0 font-mono text-[10.5px] font-semibold ${statusBadge(activeChange.status).cls}`}
        >
          {activeChange.status}
        </span>
      )}
      {children}
      {activePath && (
        <button
          type="button"
          onClick={copyPath}
          title="Copy relative file path"
          aria-label="Copy file path"
          className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded text-neutral-400 transition hover:bg-neutral-200/70 hover:text-neutral-800 dark:hover:bg-neutral-800 dark:hover:text-neutral-200"
        >
          {copied ? (
            <Check className="h-3.5 w-3.5 text-emerald-500" />
          ) : (
            <Copy className="h-3.5 w-3.5" />
          )}
        </button>
      )}
    </TopBarLocation>
  );
}

/** Embedded Neovim, one warm session per worktree. */
function NeovimView({ slug }: { slug: string }) {
  const { activePane, setActivePane } = useProjectHistory();
  const { selectedRepo, worktreeParam, openTick, consumePendingOpen } = useCodeWorkspace();

  const [session, setSession] = useState<TerminalSessionInfo | null>(null);
  const [starting, setStarting] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [exited, setExited] = useState(false);
  const xtermRef = useRef<XtermHandle | null>(null);
  const requestRef = useRef(0);

  const launch = useCallback(
    async (path?: string) => {
      const request = ++requestRef.current;
      setStarting(true);
      setError(null);
      setActivePane("main");
      try {
        const res = await api.openNeovimEditor(slug, {
          repo: selectedRepo,
          worktree: worktreeParam,
          path,
        });
        // Ignore a session for a worktree that is no longer selected
        if (request !== requestRef.current) return;
        setSession(res.session);
        setExited(!res.session.alive);
        window.setTimeout(() => xtermRef.current?.focus(), 40);
      } catch (err) {
        if (request !== requestRef.current) return;
        setError(err instanceof Error ? err.message : "Failed to start Neovim");
      } finally {
        if (request === requestRef.current) setStarting(false);
      }
    },
    [slug, selectedRepo, worktreeParam, setActivePane]
  );

  // Attach to this worktree's session, opening any file already picked in the file finder
  useEffect(() => {
    setSession(null);
    setExited(false);
    // Deferred so React's development double-mount doesn't start two Neovim processes
    const timer = window.setTimeout(() => void launch(consumePendingOpen()), 0);
    return () => {
      window.clearTimeout(timer);
      requestRef.current += 1;
    };
  }, [launch, consumePendingOpen]);

  // Open files picked in the file finder once a session is running
  useEffect(() => {
    if (!session) return;
    const path = consumePendingOpen();
    if (path) void launch(path);
  }, [openTick, session, consumePendingOpen, launch]);

  // Give the keyboard back to Neovim when its pane is focused with a shortcut
  useEffect(() => {
    if (activePane === "main") xtermRef.current?.focus();
  }, [activePane]);

  const restart = async () => {
    const current = session;
    setSession(null);
    setExited(false);
    if (current) await api.closeNeovimEditor(slug, current.id).catch(() => {});
    void launch();
  };

  return (
    <div className="relative min-h-0 flex-1 bg-white dark:bg-neutral-950">
      <TopBarActions>
        <span className="inline-flex items-center gap-1.5 text-[11px] text-neutral-500 dark:text-neutral-400">
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              session && !exited ? "bg-emerald-500" : "bg-neutral-400"
            }`}
          />
          <span className="hidden lg:inline">
            {exited ? "Neovim exited" : session ? "Neovim" : "Starting Neovim…"}
          </span>
        </span>
        <button
          type="button"
          onClick={() => void restart()}
          title="Restart Neovim"
          aria-label="Restart Neovim"
          className={barButton}
        >
          <RotateCw className="h-3 w-3" />
          <span className="hidden lg:inline">Restart</span>
        </button>
      </TopBarActions>

      {error ? (
        <EditorError
          title="Could not start embedded Neovim"
          message={error}
          onRetry={() => void launch()}
        />
      ) : session ? (
        <Suspense fallback={<Notice>Loading Neovim…</Notice>}>
          <XtermPane
            key={session.id}
            slug={slug}
            sessionId={session.id}
            onExit={() => setExited(true)}
            onReady={(handle) => {
              xtermRef.current = handle;
            }}
          />
        </Suspense>
      ) : (
        <Notice>{starting ? "Starting Neovim…" : "Preparing Neovim…"}</Notice>
      )}
    </div>
  );
}

/** Read-only file and diff viewer. */
function FileView({ slug }: { slug: string }) {
  const { theme } = useTheme();
  const phone = usePhoneLayout();
  const { activePane } = useProjectHistory();
  const {
    selectedRepo,
    selectedWorktree,
    worktreeParam,
    activePath,
    activeChange,
    changesData,
    diffBase,
    viewMode,
    setViewMode,
    repoTick,
  } = useCodeWorkspace();

  const [splitDiff, setSplitDiff] = useState(true);
  const sideBySide = splitDiff && !phone;
  // Scrolling every long line sideways is tiresome on a phone
  const [wordWrap, setWordWrap] = useState(phone);
  const [fileData, setFileData] = useState<RepoFileData | null>(null);
  const [diffData, setDiffData] = useState<RepoDiffData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const viewerRef = useRef<CodeViewerHandle | null>(null);

  // Never show one file's content under another file's name
  const target = `${selectedRepo}:${selectedWorktree}:${activePath}`;
  const [loadedTarget, setLoadedTarget] = useState(target);
  if (loadedTarget !== target) {
    setLoadedTarget(target);
    setFileData(null);
    setDiffData(null);
    setError(null);
  }

  useEffect(() => {
    if (!activePath) return;
    let active = true;
    setLoading(true);
    const request =
      viewMode === "diff"
        ? api.sourceDiff(slug, selectedRepo, activePath, diffBase, worktreeParam).then((res) => {
            if (active) setDiffData(res);
          })
        : api.sourceFile(slug, selectedRepo, activePath, worktreeParam, diffBase).then((res) => {
            if (active) setFileData(res);
          });
    request
      .then(() => {
        if (active) setError(null);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [slug, selectedRepo, worktreeParam, activePath, viewMode, diffBase, repoTick]);

  useEffect(
    () =>
      subscribeDuskCommands((cmd) => {
        if (cmd.type === "code:toggle-diff-layout") setSplitDiff((s) => !s);
        else if (cmd.type === "code:diff-nav") viewerRef.current?.goToDiff(cmd.dir);
        else if (activePane !== "main") return;
        else if (cmd.type === "scroll:lines") viewerRef.current?.scrollLines(cmd.delta);
        else if (cmd.type === "scroll:half-page") viewerRef.current?.scrollHalfPage(cmd.dir);
        else if (cmd.type === "scroll:edge") {
          if (cmd.edge === "top") viewerRef.current?.scrollToTop();
          else viewerRef.current?.scrollToBottom();
        }
      }),
    [activePane]
  );

  if (!activePath) {
    if (phone) return <Notice>No file open. Go back to choose one.</Notice>;
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
        <CodeLocation />
        <FileCode2 className="h-8 w-8 text-neutral-300 dark:text-neutral-700" />
        <p className="mt-3 text-sm font-medium text-neutral-700 dark:text-neutral-300">
          Select a file in the side panel
        </p>
        <p className="mt-1 max-w-xs text-xs text-neutral-400">
          Or press{" "}
          <kbd className="rounded border border-neutral-200 px-1 py-0.5 font-mono text-[10px] dark:border-neutral-700">
            Space f f
          </kbd>{" "}
          to find one in <span className="font-mono">{selectedRepo}</span>.
        </p>
      </div>
    );
  }

  const isDiff = viewMode === "diff";
  const data = isDiff ? diffData : fileData;
  const language = data?.language || "plaintext";
  const lines = isDiff ? undefined : fileData?.line_changes;
  const hasLineChanges = Boolean(
    lines && lines.added.length + lines.modified.length + lines.deleted.length > 0
  );
  const canDiff = Boolean(changesData?.is_git_repo && (activeChange || isDiff));

  const topBar = (
    <>
      <CodeLocation>
        {lines && hasLineChanges && (
          <span
            title={`Changed lines vs ${lines.base_label || diffBase}`}
            className="hidden shrink-0 space-x-1 font-mono text-[10.5px] lg:inline"
          >
            {lines.added.length > 0 && (
              <span className="text-emerald-600 dark:text-emerald-400">+{lines.added.length}</span>
            )}
            {lines.modified.length > 0 && (
              <span className="text-sky-600 dark:text-sky-400">~{lines.modified.length}</span>
            )}
            {lines.deleted.length > 0 && (
              <span className="text-rose-600 dark:text-rose-400">-{lines.deleted.length}</span>
            )}
          </span>
        )}
      </CodeLocation>

      <TopBarActions>
        <span className="hidden text-[11px] text-neutral-400 xl:inline">{language} · read-only</span>
        {canDiff && (
          <div className="inline-flex h-6 items-center rounded-md bg-neutral-200/70 p-0.5 text-[11px] dark:bg-neutral-900">
            {(["code", "diff"] as const).map((id) => (
              <button
                key={id}
                type="button"
                onClick={() => setViewMode(id)}
                aria-pressed={viewMode === id}
                className={`h-5 rounded px-2 font-medium transition ${
                  viewMode === id
                    ? "bg-white text-neutral-950 shadow-2xs dark:bg-neutral-800 dark:text-neutral-50"
                    : "text-neutral-500 hover:text-neutral-900 dark:text-neutral-400 dark:hover:text-neutral-100"
                }`}
              >
                {id === "code" ? "File" : "Diff"}
              </button>
            ))}
          </div>
        )}
        {isDiff && (
          <button
            type="button"
            onClick={() => setSplitDiff((s) => !s)}
            title={sideBySide ? "Switch to inline diff" : "Switch to split diff"}
            className={barButton}
          >
            {sideBySide ? <Columns2 className="h-3.5 w-3.5" /> : <Rows2 className="h-3.5 w-3.5" />}
            {sideBySide ? "Split" : "Inline"}
          </button>
        )}
        <button
          type="button"
          onClick={() => setWordWrap((w) => !w)}
          title={wordWrap ? "Disable word wrap" : "Enable word wrap"}
          aria-label="Word wrap"
          aria-pressed={wordWrap}
          className={`${barButton} !px-1.5 ${
            wordWrap ? "!bg-neutral-200 !text-neutral-950 dark:!bg-neutral-700 dark:!text-neutral-50" : ""
          }`}
        >
          <WrapText className="h-3.5 w-3.5" />
        </button>
      </TopBarActions>
    </>
  );

  const phoneBar = (
    <>
      <PhoneHeaderActions>
        <button
          type="button"
          onClick={() => setWordWrap((w) => !w)}
          aria-label="Word wrap"
          aria-pressed={wordWrap}
          className={`${phoneIconButton} ${wordWrap ? "bg-neutral-200/70 dark:bg-neutral-800" : ""}`}
        >
          <WrapText className="h-5 w-5" />
        </button>
      </PhoneHeaderActions>
      {canDiff && (
        <div className="flex shrink-0 border-b border-neutral-200 px-3 py-2 dark:border-neutral-800">
          <PhoneSegments<CodeViewMode>
            label="Show"
            options={[
              { id: "code", label: "File" },
              { id: "diff", label: "Diff" },
            ]}
            value={viewMode}
            onChange={setViewMode}
          />
        </div>
      )}
    </>
  );

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-white dark:bg-neutral-950">
      {phone ? phoneBar : topBar}

      {error ? (
        <div className="m-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
          {error}
        </div>
      ) : data?.binary ? (
        <Notice>Binary file preview is not supported.</Notice>
      ) : !data ? (
        <Notice>{loading ? "Loading…" : null}</Notice>
      ) : (
        <div className="relative min-h-0 flex-1">
          <Suspense fallback={<Notice>Loading editor…</Notice>}>
            <CodeMirrorViewer
              key={`${target}:${viewMode}`}
              mode={viewMode}
              language={language}
              filePath={activePath}
              theme={theme}
              code={fileData?.content || ""}
              original={diffData?.original || ""}
              modified={diffData?.modified || ""}
              lineChanges={fileData?.line_changes}
              sideBySide={sideBySide}
              wordWrap={wordWrap}
              compact={phone}
              onReady={(handle) => {
                viewerRef.current = handle;
              }}
            />
          </Suspense>
        </div>
      )}

      {phone && (
        <div className="flex shrink-0 gap-2 border-t border-neutral-200 px-3 py-2 dark:border-neutral-800">
          {(isDiff || hasLineChanges) && (
            <>
              <button
                type="button"
                onClick={() => viewerRef.current?.goToDiff("prev")}
                aria-label="Previous change"
                className={`${phoneButton} w-12 px-0`}
              >
                <ArrowUp className="h-5 w-5" />
              </button>
              <button
                type="button"
                onClick={() => viewerRef.current?.goToDiff("next")}
                aria-label="Next change"
                className={`${phoneButton} w-12 px-0`}
              >
                <ArrowDown className="h-5 w-5" />
              </button>
            </>
          )}
          <PhoneAskButton path={activePath} label="Ask agent about this file" wide />
        </div>
      )}
    </div>
  );
}
