export interface ProjectStats {
  total_pages: number;
  zones: Record<string, number>;
  active_epics: number;
  active_tasks: number;
  stale_pages: number;
  unresolved_links: number;
  excalidraw_count: number;
}

export interface SourceDetail {
  path: string;
  branch: string;
  remote: string;
}

export interface ProjectSummary {
  slug: string;
  name: string;
  vault_path: string;
  vault_exists: boolean;
  sources: Record<string, string>;
  source_details?: Record<string, SourceDetail>;
  created_at: string;
  areas?: string[];
  stats: ProjectStats | null;
}

export interface VaultGitStatus {
  is_git_repo: boolean;
  hook_installed: boolean;
  remote_name: string;
  remote_url: string;
  branch: string;
  configured_branch: string;
  user_name: string;
  user_email: string;
  head_commit: string | null;
  ahead: number;
  behind: number;
  changed_files: Array<{ status: string; path: string }>;
  has_uncommitted_changes: boolean;
}

/** Running: it reported nothing yet. Stopped: it ended without saying it was done. */
export type AgentRunStatus = "running" | "working" | "needs_you" | "done" | "stopped";

/** One run of an agent. */
export interface BackgroundAgentRun {
  id: number;
  status: AgentRunStatus;
  /** What the agent last said about it, or empty. */
  summary: string;
  /** Its session is open. That can also be after the agent is done. */
  running: boolean;
  /** Its terminal. Stays readable after the run ended, until the next run or until Dusk stops. */
  terminal_id: string | null;
  resumable: boolean;
  started_at: string;
  /** Null while it runs, or if Dusk was killed during the run. */
  ended_at: string | null;
}

/** An agent the user designed for a project. */
export interface BackgroundAgent {
  id: number;
  name: string;
  description: string;
  instructions: string;
  /** A terminal preset id. */
  cli: string;
  folder: string;
  folder_label: string;
  folder_exists: boolean;
  /** Goes up with each edit. */
  version: number;
  updated_at: string;
  /** The last run. */
  run: BackgroundAgentRun | null;
  /** Comes with Dusk. */
  predefined: boolean;
  /** Comes with Dusk, but the user changed its instructions. */
  edited: boolean;
}

/** The settings to change, and the version they were changed from. */
export interface BackgroundAgentEdit {
  version: number;
  name?: string;
  description?: string;
  instructions?: string;
  cli?: string;
  folder?: string;
}

export interface TerminalPreset {
  id: string;
  label: string;
  description: string;
  available: boolean;
  binary: string | null;
  is_shell: boolean;
}

export interface TerminalSessionInfo {
  id: string;
  project: string;
  preset: string;
  label: string;
  name?: string;
  record_id?: string | null;
  cli_session_id?: string | null;
  cwd: string;
  cwd_label: string;
  cols: number;
  rows: number;
  alive: boolean;
  exit_code: number | null;
  created_at: string;
  /** A tab left open when Dusk last stopped; it resumes when selected. */
  dormant?: boolean;
}

export interface SavedAgentSession {
  id: string;
  project: string;
  preset: string;
  preset_label: string;
  name: string;
  cwd: string;
  cwd_label: string;
  cli_session_id: string | null;
  resumable: boolean;
  created_at: string;
  last_used_at: string;
  active_terminal_id?: string | null;
}

export interface RepoTreeEntry {
  name: string;
  path: string;
  kind: "dir" | "file";
  size: number | null;
  language: string | null;
}

export interface RepoFileMatch {
  name: string;
  path: string;
  language: string;
}

export interface WorktreeInfo {
  path: string;
  name: string;
  branch: string | null;
  head: string | null;
  is_main: boolean;
  detached: boolean;
  bare: boolean;
  is_registered?: boolean;
  is_runtime_active?: boolean;
  is_default?: boolean;
}

export interface WorktreeDefaultInfo {
  path: string;
  reason: "runtime" | "tracked_branch" | "source_repo";
}

export interface SourceBranches {
  remote_name: string;
  /** Where a new branch starts unless told otherwise: the tracked branch. */
  default: string | null;
  local: string[];
  remote: string[];
}

export interface DiscoveredGitRepo {
  name: string;
  slug: string;
  path: string;
  default_branch: string;
  worktree_count: number;
}

export type NeovimConfigMode = "default" | "appname" | "custom_init" | "clean";
export type CodeEditorChoice = "codemirror" | "neovim" | "vscode";

export interface DuskSettings {
  version: number;
  editor: {
    code_editor: CodeEditorChoice;
    neovim_enabled: boolean;
    neovim_binary: string;
    neovim_config_mode: NeovimConfigMode;
    neovim_appname: string;
    neovim_config_path: string;
    neovim_restore_session: boolean;
    vscode_binary: string;
    terminal_font_family: string;
    terminal_font_size: number;
  };
  defaults: {
    agent_preset: string;
  };
}

/** Whether an editor's program was found on this machine. */
export interface EditorStatusInfo {
  available: boolean;
  binary: string | null;
  version: string | null;
}

/** The theme, kept on the server; null until this browser first sends it. */
export interface Appearance {
  theme: "light" | "dark" | null;
  dark_theme: "dark" | "dim" | null;
}

export interface SettingsResponse {
  settings: DuskSettings;
  appearance: Appearance;
  neovim: EditorStatusInfo;
  vscode: EditorStatusInfo;
  dusk_home: string;
  version: string;
}

export interface RuntimeInfraRow {
  name: string;
  port: number | null;
  state: "up" | "DOWN" | "unknown";
  optional: boolean;
}

/** A process Dusk didn't start. `started` tells it apart from a later process with the same PID. */
export interface RuntimeExternalProcess {
  pid: number;
  started: number;
  command: string;
}

/** What is in a service's way: something on its port, or a copy started outside Dusk. */
export interface RuntimeExternal {
  reason: string;
  container: string | null;
  /** False for containers and other Dusk services, which have their own way to stop. */
  stoppable: boolean;
  processes: RuntimeExternalProcess[];
}

export interface RuntimeExternalRow extends RuntimeExternal {
  service: string;
  port: number | null;
  optional: boolean;
}

/** Processes the user agreed to stop, per service. */
export type RuntimeReplace = Record<string, Pick<RuntimeExternalProcess, "pid" | "started">[]>;

/** A text file as it was read. `hash` lets the server refuse a save if the file changed since. */
export interface EditableText {
  name: string;
  path: string;
  content: string;
  hash: string;
}

export type McpStatus =
  | "ready"
  | "login needed"
  | "not approved"
  | "changed"
  | "missing secret"
  | "invalid";

/** One entry of a project's _meta/mcp.yaml. */
export interface McpServer {
  name: string;
  status: McpStatus;
  /** What is wrong with an invalid entry. */
  problem: string;
  /** As written in the file, so secrets are ${NAME}. */
  settings: {
    url?: string;
    headers?: Record<string, string>;
    command?: string;
    args?: string[];
    env?: Record<string, string>;
    hide?: string[];
  };
  /** Identifies these exact settings; an approval names the ones the user saw. */
  fingerprint: string;
  secrets: { name: string; saved: boolean }[];
  /** The tools agents get, by the name they see. */
  tools: { name: string; description: string }[];
  logged_in: boolean;
}

export interface McpServersData {
  servers: McpServer[];
  /** Why the file cannot be read, if it cannot. */
  error: string | null;
  /** What connecting to the server showed, after an approval, check or login. */
  notes: string[];
}

export interface NewMcpServer {
  name: string;
  url?: string;
  headers?: Record<string, string>;
  command?: string;
  env?: Record<string, string>;
}

/** What happened to one service or infra entry in an `up`, restart or switch. */
export interface RuntimeStartRow {
  name: string;
  action: string;
  reason?: string;
}

/** What happened to one service or infra entry in a `down`. */
export interface RuntimeStopRow {
  name: string;
  action: string;
  notes?: string[];
}

export interface RuntimeServiceRow {
  name: string;
  source: string;
  workdir: string;
  port: number | null;
  health_url: string | null;
  state: "up" | "external" | "DOWN";
  pid: number | null;
  external: RuntimeExternal | null;
  worktree: string | null;
  worktree_name: string | null;
  branch: string | null;
  uncommitted: number;
  switch_group: string | null;
  optional: boolean;
  log_path: string;
  has_log: boolean;
  links: Record<string, string>;
}

export interface RuntimeSharedEnvRow {
  name: string;
  path: string;
  exists: boolean;
  template: string | null;
  source: string | null;
  description: string;
}

export interface RuntimeStatusData {
  project: string;
  configured: boolean;
  manifest_path: string;
  runtime_dir: string;
  errors: string[];
  warnings: string[];
  infra: RuntimeInfraRow[];
  services: RuntimeServiceRow[];
  shared_envs: RuntimeSharedEnvRow[];
}

export interface FileLineChanges {
  added: number[];
  modified: number[];
  deleted: number[];
  base: string;
  base_label: string;
}

export interface RepoFileData {
  project: string;
  repo: string;
  path: string;
  language: string;
  content: string;
  size: number;
  line_count: number;
  binary: boolean;
  truncated: boolean;
  line_changes?: FileLineChanges;
}

export interface RepoChangeItem {
  path: string;
  status: "M" | "A" | "D" | "R" | "U" | string;
  staged: boolean;
  unstaged: boolean;
  untracked: boolean;
  additions: number;
  deletions: number;
  language: string;
}

export interface RepoChangesData {
  project: string;
  repo: string;
  is_git_repo: boolean;
  branch: string | null;
  head: string | null;
  tracked_branch: string;
  base: string;
  base_label: string;
  changes: RepoChangeItem[];
  total_additions: number;
  total_deletions: number;
}

export interface RepoDiffData {
  project: string;
  repo: string;
  path: string;
  language: string;
  base: string;
  base_label: string;
  status: string;
  binary: boolean;
  original: string;
  modified: string;
}

export interface GitPushResult {
  project: string;
  pushed: boolean;
  blocked_by_audit: boolean;
  committed?: boolean;
  commit?: string | null;
  remote?: string;
  branch?: string;
  message: string;
  error_count?: number;
  drift_count?: number;
  findings?: AuditFinding[];
  git: VaultGitStatus;
}

export interface TreeNode {
  name: string;
  path: string;
  kind: "folder" | "page" | "excalidraw";
  type?: string | null;
  status?: string | null;
  updated?: string | null;
  children?: TreeNode[];
}

export interface DashboardRow {
  path: string;
  status?: string | null;
  priority?: string | null;
  kind?: string | null;
  owner?: string | null;
  epic?: string | null;
  parent?: string | null;
  source_repo?: string | null;
  last_validated_commit?: string | null;
  ttl_days?: number | string | null;
  updated?: string | null;
  created?: string | null;
  age_days?: number | null;
  is_stale?: boolean;
}

export interface DashboardData {
  project: ProjectSummary;
  epics: DashboardRow[];
  tasks: DashboardRow[];
  freshness: DashboardRow[];
  decisions: DashboardRow[];
  handovers: DashboardRow[];
  drawings: string[];
}

export interface PageData {
  path: string;
  hash?: string;
  zone?: string;
  is_excalidraw: boolean;
  frontmatter: Record<string, unknown> | null;
  content: string;
  links: string[];
  backlinks: string[];
  unresolved_links: string[];
  link_map: Record<string, string | null>;
  audit_assertions?: Array<Record<string, string>>;
}

export interface SearchHit {
  path: string;
  type?: string | null;
  filename_match: boolean;
  match_count: number;
  lines: Array<{ line: number; snippet: string }>;
}

export interface SearchData {
  hits: SearchHit[];
  total: number;
}

export interface AuditFinding {
  level: "error" | "drift";
  page: string;
  message: string;
  details: Record<string, unknown>;
}

export interface AuditData {
  project: string;
  graph_only: boolean;
  clean: boolean;
  error_count: number;
  drift_count: number;
  findings: AuditFinding[];
}

export interface ExcalidrawElement {
  id: string;
  type: string;
  x: number;
  y: number;
  width: number;
  height: number;
  strokeColor?: string;
  backgroundColor?: string;
  strokeWidth?: number;
  strokeStyle?: string;
  opacity?: number;
  roundness?: unknown;
  isDeleted?: boolean;
  points?: Array<[number, number]>;
  endArrowhead?: string | null;
  name?: string;
  text?: string;
  fontSize?: number;
  fontFamily?: number;
  lineHeight?: number;
  textAlign?: string;
}

export interface ExcalidrawScene {
  type: string;
  version?: number;
  source?: string;
  elements: ExcalidrawElement[];
  appState?: Record<string, unknown>;
  files?: Record<string, unknown>;
}

/** A failed API response. Network failures reject with the browser's own error instead. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      if (body?.detail) message = body.detail;
    } catch {
      // ignore json parse failure
    }
    throw new ApiError(message, res.status);
  }
  return res.json() as Promise<T>;
}

/** Screen state shared by all projects, kept on the server. */
export interface GlobalUiState {
  agent_panel?: { open?: boolean; width?: number };
  side_panel?: { width?: number; collapsed?: boolean };
}

export type ProjectMode = "docs" | "code" | "runtime" | "diagrams";

/** A project's own state, kept on the server. */
export interface ProjectState {
  mode: ProjectMode | null;
  /** The saved session record of the active agent tab; tab ids change on restart. */
  active_agent_session: string | null;
}

/** Docs mode: the current page, and the back and forward stacks, newest first. */
export interface DocsState {
  current_page: string | null;
  back: string[];
  forward: string[];
}

/** Diagrams mode: the drawing open in the project. */
export interface DiagramsState {
  open_drawing: string | null;
}

/** Runtime mode: the selected log (a service name or "infra") and the log filter. */
export interface RuntimeViewState {
  selected_log: string | null;
  filter: string | null;
}

const mcpUrl = (slug: string, path = "") => `/api/projects/${encodeURIComponent(slug)}/mcp${path}`;

const agentsUrl = (slug: string, id?: number) =>
  `/api/projects/${encodeURIComponent(slug)}/agents${id === undefined ? "" : `/${id}`}`;

function postJson<T>(url: string, value: unknown) {
  return fetchJson<T>(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(value),
  });
}

/** Keepalive requests outlive the page, but browsers cap their body at 64 KB. */
const KEEPALIVE_LIMIT = 60_000;

function putJson<T>(url: string, value: unknown, keepalive = false) {
  const body = JSON.stringify(value);
  return fetchJson<T>(url, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body,
    keepalive: keepalive && body.length < KEEPALIVE_LIMIT,
  });
}

export const api = {
  uiState: () => fetchJson<GlobalUiState>("/api/ui-state"),
  saveUiState: (section: keyof GlobalUiState, value: unknown, keepalive = false) =>
    putJson(`/api/ui-state/${section}`, value, keepalive),
  projectState: (slug: string) =>
    fetchJson<ProjectState>(`/api/projects/${encodeURIComponent(slug)}/state`),
  saveProjectState: (slug: string, value: Partial<ProjectState>, keepalive = false) =>
    putJson<ProjectState>(`/api/projects/${encodeURIComponent(slug)}/state`, value, keepalive),
  docsState: (slug: string) =>
    fetchJson<DocsState>(`/api/projects/${encodeURIComponent(slug)}/docs-state`),
  saveDocsState: (slug: string, value: DocsState, keepalive = false) =>
    putJson<DocsState>(`/api/projects/${encodeURIComponent(slug)}/docs-state`, value, keepalive),
  codeState: (slug: string) =>
    fetchJson<Record<string, unknown>>(`/api/projects/${encodeURIComponent(slug)}/code-state`),
  saveCodeState: (slug: string, value: unknown, keepalive = false) =>
    putJson(`/api/projects/${encodeURIComponent(slug)}/code-state`, value, keepalive),
  diagramsState: (slug: string) =>
    fetchJson<DiagramsState>(`/api/projects/${encodeURIComponent(slug)}/diagrams-state`),
  saveDiagramsState: (slug: string, value: DiagramsState) =>
    putJson<DiagramsState>(`/api/projects/${encodeURIComponent(slug)}/diagrams-state`, value),
  runtimeView: (slug: string) =>
    fetchJson<RuntimeViewState>(`/api/projects/${encodeURIComponent(slug)}/runtime-view`),
  saveRuntimeView: (slug: string, value: RuntimeViewState, keepalive = false) =>
    putJson<RuntimeViewState>(
      `/api/projects/${encodeURIComponent(slug)}/runtime-view`,
      value,
      keepalive
    ),
  projects: () => fetchJson<{ projects: ProjectSummary[] }>("/api/projects"),
  createProject: (payload: {
    name: string;
    sources?: Array<{ name?: string; path: string; branch?: string; remote?: string }>;
    vault_path?: string;
    areas?: string[];
    init_git?: boolean;
  }) =>
    fetchJson<{
      project: ProjectSummary;
      attached: boolean;
      git_initialized: boolean;
    }>("/api/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  project: (slug: string) =>
    fetchJson<{ project: Omit<ProjectSummary, "areas" | "stats"> }>(
      `/api/projects/${encodeURIComponent(slug)}`
    ),
  dashboard: (slug: string) =>
    fetchJson<DashboardData>(`/api/projects/${encodeURIComponent(slug)}/dashboard`),
  tree: (slug: string) =>
    fetchJson<{ project: string; tree: TreeNode[] }>(
      `/api/projects/${encodeURIComponent(slug)}/tree`
    ),
  page: (slug: string, path: string) =>
    fetchJson<PageData>(
      `/api/projects/${encodeURIComponent(slug)}/page?path=${encodeURIComponent(path)}`
    ),
  search: (slug: string, q: string) =>
    fetchJson<SearchData>(
      `/api/projects/${encodeURIComponent(slug)}/search?q=${encodeURIComponent(q)}`
    ),
  audit: (slug: string, graphOnly: boolean) =>
    fetchJson<AuditData>(
      `/api/projects/${encodeURIComponent(slug)}/audit?graph_only=${graphOnly}`
    ),
  excalidraw: (slug: string, path: string) =>
    fetchJson<{ path: string; scene: ExcalidrawScene }>(
      `/api/projects/${encodeURIComponent(slug)}/excalidraw?path=${encodeURIComponent(path)}`
    ),
  saveExcalidraw: (slug: string, path: string, scene: ExcalidrawScene) =>
    fetchJson<{ path: string; saved: boolean; element_count: number }>(
      `/api/projects/${encodeURIComponent(slug)}/excalidraw`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path, scene }),
      }
    ),
  createExcalidraw: (slug: string, name: string) =>
    fetchJson<{ path: string; created: boolean }>(
      `/api/projects/${encodeURIComponent(slug)}/excalidraw`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      }
    ),
  addSource: (
    slug: string,
    payload: { name?: string; path: string; branch?: string; remote?: string; add_area?: boolean }
  ) =>
    fetchJson<{
      project: ProjectSummary;
      added: { name: string; path: string; branch: string; remote: string };
      areas: string[] | null;
    }>(`/api/projects/${encodeURIComponent(slug)}/sources`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  updateSource: (slug: string, repoName: string, payload: { branch: string; remote?: string }) =>
    fetchJson<{ project: ProjectSummary }>(
      `/api/projects/${encodeURIComponent(slug)}/sources/${encodeURIComponent(repoName)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  removeSource: (slug: string, repoName: string) =>
    fetchJson<{ project: ProjectSummary; removed: string }>(
      `/api/projects/${encodeURIComponent(slug)}/sources/${encodeURIComponent(repoName)}`,
      { method: "DELETE" }
    ),
  gitStatus: (slug: string) =>
    fetchJson<{ project: string; git: VaultGitStatus }>(
      `/api/projects/${encodeURIComponent(slug)}/git`
    ),
  gitConfigure: (
    slug: string,
    payload: {
      remote_url?: string;
      branch?: string;
      user_name?: string;
      user_email?: string;
    }
  ) =>
    fetchJson<{ project: string; git: VaultGitStatus }>(
      `/api/projects/${encodeURIComponent(slug)}/git`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  gitPull: (slug: string) =>
    fetchJson<{
      project: string;
      pulled: boolean;
      head_commit: string | null;
      output: string;
      git: VaultGitStatus;
    }>(`/api/projects/${encodeURIComponent(slug)}/git/pull`, { method: "POST" }),
  gitPush: (slug: string, payload: { message?: string; fetch_sources?: boolean }) =>
    fetchJson<GitPushResult>(`/api/projects/${encodeURIComponent(slug)}/git/push`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  pickFolder: (prompt?: string) =>
    fetchJson<{ path: string | null; cancelled: boolean }>("/api/system/pick-folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(prompt ? { prompt } : {}),
    }),
  discoverGitRepos: (refresh = false) =>
    fetchJson<{ repos: DiscoveredGitRepo[] }>(
      `/api/system/git-repos?refresh=${refresh ? "true" : "false"}`
    ),
  getSettings: () => fetchJson<SettingsResponse>("/api/settings"),
  saveAppearance: (value: Partial<Appearance>) =>
    putJson<{ appearance: Appearance }>("/api/settings/appearance", value),
  updateSettings: (payload: Partial<DuskSettings>) =>
    fetchJson<SettingsResponse>("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  openNeovimEditor: (
    slug: string,
    payload: { repo: string; worktree?: string; path?: string; cols?: number; rows?: number }
  ) =>
    fetchJson<{ project: string; session: TerminalSessionInfo; reused: boolean }>(
      `/api/projects/${encodeURIComponent(slug)}/editor/open`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  closeNeovimEditor: (slug: string, sessionId: string) =>
    fetchJson<{ deleted: boolean; id: string }>(
      `/api/projects/${encodeURIComponent(slug)}/editor/${encodeURIComponent(sessionId)}`,
      { method: "DELETE" }
    ),
  /** Opens a file in `window`, or prepares a new window. 409: still loading. 404: gone. */
  openVSCode: (
    slug: string,
    payload: { repo: string; worktree?: string; path?: string; window?: string }
  ) =>
    postJson<{ window: string; folder: string; file: string | null }>(
      `/api/projects/${encodeURIComponent(slug)}/vscode/open`,
      payload
    ),
  closeVSCodeWindow: (id: string, keepalive = false) =>
    fetchJson<{ deleted: boolean; id: string }>(`/api/vscode/windows/${encodeURIComponent(id)}`, {
      method: "DELETE",
      keepalive,
    }),
  restartVSCode: () => postJson<{ restarted: boolean }>("/api/vscode/restart", {}),
  terminalPresets: () =>
    fetchJson<{ presets: TerminalPreset[] }>("/api/terminals/presets"),
  listTerminals: (slug: string) =>
    fetchJson<{ project: string; sessions: TerminalSessionInfo[] }>(
      `/api/projects/${encodeURIComponent(slug)}/terminals`
    ),
  terminalFiles: (slug: string, sessionId: string) =>
    fetchJson<{ cwd: string; files: string[]; truncated: boolean }>(
      `/api/projects/${encodeURIComponent(slug)}/terminals/${encodeURIComponent(sessionId)}/files`
    ),
  terminalHistory: (slug: string, cwd?: string) => {
    const params = new URLSearchParams();
    if (cwd) params.set("cwd", cwd);
    const qs = params.toString();
    return fetchJson<{ project: string; sessions: SavedAgentSession[] }>(
      `/api/projects/${encodeURIComponent(slug)}/terminals/history${qs ? `?${qs}` : ""}`
    );
  },
  renameTerminalHistory: (slug: string, recordId: string, name: string) =>
    fetchJson<{ project: string; session: SavedAgentSession }>(
      `/api/projects/${encodeURIComponent(slug)}/terminals/history/${encodeURIComponent(recordId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      }
    ),
  deleteTerminalHistory: (slug: string, recordId: string) =>
    fetchJson<{ deleted: boolean; id: string }>(
      `/api/projects/${encodeURIComponent(slug)}/terminals/history/${encodeURIComponent(recordId)}`,
      { method: "DELETE" }
    ),
  createTerminal: (
    slug: string,
    payload: {
      preset?: string;
      cwd?: string;
      name?: string;
      resume_record_id?: string;
      cols?: number;
      rows?: number;
    }
  ) =>
    fetchJson<{ project: string; session: TerminalSessionInfo }>(
      `/api/projects/${encodeURIComponent(slug)}/terminals`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  renameTerminal: (slug: string, sessionId: string, name: string) =>
    fetchJson<{ project: string; session: TerminalSessionInfo }>(
      `/api/projects/${encodeURIComponent(slug)}/terminals/${encodeURIComponent(sessionId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      }
    ),
  deleteTerminal: (slug: string, sessionId: string) =>
    fetchJson<{ deleted: boolean; id: string }>(
      `/api/projects/${encodeURIComponent(slug)}/terminals/${encodeURIComponent(sessionId)}`,
      { method: "DELETE" }
    ),
  projectWorktrees: (slug: string) =>
    fetchJson<{
      project: string;
      repos: Record<string, WorktreeInfo[]>;
      defaults?: Record<string, WorktreeDefaultInfo>;
    }>(`/api/projects/${encodeURIComponent(slug)}/worktrees`),
  sourceBranches: (slug: string, repo: string) =>
    fetchJson<SourceBranches>(
      `/api/projects/${encodeURIComponent(slug)}/sources/${encodeURIComponent(repo)}/branches`
    ),
  createWorktree: (
    slug: string,
    repo: string,
    payload: { branch: string; base?: string; folder?: string }
  ) =>
    fetchJson<{ worktree: WorktreeInfo }>(
      `/api/projects/${encodeURIComponent(slug)}/sources/${encodeURIComponent(repo)}/worktrees`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  sourceTree: (slug: string, repo: string, dir = "", worktree?: string) => {
    const params = new URLSearchParams({ dir });
    if (worktree) params.set("worktree", worktree);
    return fetchJson<{
      project: string;
      repo: string;
      worktree: string;
      dir: string;
      entries: RepoTreeEntry[];
    }>(`/api/projects/${encodeURIComponent(slug)}/sources/${encodeURIComponent(repo)}/tree?${params}`);
  },
  sourceFiles: (slug: string, repo: string, q = "", limit = 100, worktree?: string) => {
    const params = new URLSearchParams({ q, limit: String(limit) });
    if (worktree) params.set("worktree", worktree);
    return fetchJson<{
      project: string;
      repo: string;
      worktree: string;
      files: RepoFileMatch[];
    }>(`/api/projects/${encodeURIComponent(slug)}/sources/${encodeURIComponent(repo)}/files?${params}`);
  },
  sourceFile: (
    slug: string,
    repo: string,
    path: string,
    worktree?: string,
    base: "HEAD" | "tracked" = "HEAD"
  ) => {
    const params = new URLSearchParams({ path, base });
    if (worktree) params.set("worktree", worktree);
    return fetchJson<RepoFileData>(
      `/api/projects/${encodeURIComponent(slug)}/sources/${encodeURIComponent(repo)}/file?${params}`
    );
  },
  sourceChanges: (
    slug: string,
    repo: string,
    base: "HEAD" | "tracked" = "HEAD",
    worktree?: string
  ) => {
    const params = new URLSearchParams({ base });
    if (worktree) params.set("worktree", worktree);
    return fetchJson<RepoChangesData>(
      `/api/projects/${encodeURIComponent(slug)}/sources/${encodeURIComponent(repo)}/changes?${params}`
    );
  },
  sourceDiff: (
    slug: string,
    repo: string,
    path: string,
    base: "HEAD" | "tracked" = "HEAD",
    worktree?: string
  ) => {
    const params = new URLSearchParams({ path, base });
    if (worktree) params.set("worktree", worktree);
    return fetchJson<RepoDiffData>(
      `/api/projects/${encodeURIComponent(slug)}/sources/${encodeURIComponent(repo)}/diff?${params}`
    );
  },
  runtimeStatus: (slug: string) =>
    fetchJson<RuntimeStatusData>(
      `/api/projects/${encodeURIComponent(slug)}/runtime/status`
    ),
  /** Processes Dusk didn't start that are in the way of a command, before running it. */
  runtimeExternals: (
    slug: string,
    query: { service?: string; beforeRestart?: boolean; includeGroup?: boolean } = {}
  ) => {
    const params = new URLSearchParams();
    if (query.service) params.set("service", query.service);
    if (query.beforeRestart) params.set("before_restart", "true");
    if (query.includeGroup) params.set("include_group", "true");
    return fetchJson<{ externals: RuntimeExternalRow[] }>(
      `/api/projects/${encodeURIComponent(slug)}/runtime/externals?${params}`
    );
  },
  runtimeUp: (
    slug: string,
    payload: {
      services?: string[];
      worktree_overrides?: Record<string, string>;
      start_infra?: boolean;
      replace?: RuntimeReplace;
    } = {}
  ) =>
    fetchJson<{ infra: RuntimeStartRow[]; services: RuntimeStartRow[]; status: RuntimeStatusData }>(
      `/api/projects/${encodeURIComponent(slug)}/runtime/up`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  runtimeDown: (slug: string, includeInfra = false) =>
    fetchJson<{ services: RuntimeStopRow[]; infra: RuntimeStopRow[]; status: RuntimeStatusData }>(
      `/api/projects/${encodeURIComponent(slug)}/runtime/down`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ include_infra: includeInfra }),
      }
    ),
  runtimeRestart: (slug: string, service: string, replace: RuntimeReplace = {}) =>
    fetchJson<{ start: RuntimeStartRow; status: RuntimeStatusData }>(
      `/api/projects/${encodeURIComponent(slug)}/runtime/services/${encodeURIComponent(
        service
      )}/restart`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ replace }),
      }
    ),
  runtimeStop: (slug: string, service: string) =>
    fetchJson<{ status: RuntimeStatusData }>(
      `/api/projects/${encodeURIComponent(slug)}/runtime/services/${encodeURIComponent(
        service
      )}/stop`,
      { method: "POST" }
    ),
  runtimeSwitch: (
    slug: string,
    service: string,
    payload: { worktree?: string; include_group?: boolean; replace?: RuntimeReplace }
  ) =>
    fetchJson<{ worktree: string; switched: RuntimeStartRow[]; status: RuntimeStatusData }>(
      `/api/projects/${encodeURIComponent(slug)}/runtime/services/${encodeURIComponent(
        service
      )}/switch`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  runtimeEnvsInit: (slug: string) =>
    fetchJson<{ status: RuntimeStatusData }>(
      `/api/projects/${encodeURIComponent(slug)}/runtime/envs/init`,
      { method: "POST" }
    ),
  runtimeManifestRead: (slug: string) =>
    fetchJson<EditableText>(`/api/projects/${encodeURIComponent(slug)}/runtime/manifest`),
  runtimeManifestWrite: (slug: string, content: string, baseHash: string) =>
    fetchJson<{ status: RuntimeStatusData }>(
      `/api/projects/${encodeURIComponent(slug)}/runtime/manifest`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content, base_hash: baseHash }),
      }
    ),
  runtimeEnvRead: (slug: string, envName: string) =>
    fetchJson<EditableText>(
      `/api/projects/${encodeURIComponent(slug)}/runtime/envs/${encodeURIComponent(envName)}`
    ),
  runtimeEnvWrite: (slug: string, envName: string, content: string, baseHash: string) =>
    fetchJson<{ status: RuntimeStatusData }>(
      `/api/projects/${encodeURIComponent(slug)}/runtime/envs/${encodeURIComponent(envName)}`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content, base_hash: baseHash }),
      }
    ),
  backgroundAgents: (slug: string) => fetchJson<{ agents: BackgroundAgent[] }>(agentsUrl(slug)),
  updateBackgroundAgent: (slug: string, id: number, edit: BackgroundAgentEdit) =>
    putJson<{ agents: BackgroundAgent[] }>(agentsUrl(slug, id), edit),
  /** Runs, stops or resumes an agent. */
  controlBackgroundAgent: (slug: string, id: number, action: "run" | "stop" | "resume") =>
    postJson<{ agents: BackgroundAgent[] }>(`${agentsUrl(slug, id)}/${action}`, {}),
  backgroundAgentRuns: (slug: string, id: number) =>
    fetchJson<{ runs: BackgroundAgentRun[] }>(`${agentsUrl(slug, id)}/runs`),
  /** Gives an agent that comes with Dusk its own instructions again. */
  resetBackgroundAgent: (slug: string, id: number, version: number) =>
    postJson<{ agents: BackgroundAgent[] }>(`${agentsUrl(slug, id)}/reset`, { version }),
  deleteBackgroundAgent: (slug: string, id: number) =>
    fetchJson<{ agents: BackgroundAgent[] }>(agentsUrl(slug, id), { method: "DELETE" }),
  mcpServers: (slug: string) => fetchJson<McpServersData>(mcpUrl(slug)),
  addMcpServer: (slug: string, server: NewMcpServer) =>
    postJson<McpServersData>(mcpUrl(slug, "/servers"), server),
  removeMcpServer: (slug: string, name: string) =>
    fetchJson<McpServersData>(mcpUrl(slug, `/servers/${encodeURIComponent(name)}`), { method: "DELETE" }),
  /** Can take minutes: it waits for the user if the server asks for a login. */
  approveMcpServer: (slug: string, name: string, fingerprint: string) =>
    postJson<McpServersData>(mcpUrl(slug, `/servers/${encodeURIComponent(name)}/approve`), { fingerprint }),
  checkMcpServer: (slug: string, name: string) =>
    postJson<McpServersData>(mcpUrl(slug, `/servers/${encodeURIComponent(name)}/check`), {}),
  /** Can take minutes: it waits for the user. */
  loginMcpServer: (slug: string, name: string) =>
    postJson<McpServersData>(mcpUrl(slug, `/servers/${encodeURIComponent(name)}/login`), {}),
  logoutMcpServer: (slug: string, name: string) =>
    postJson<McpServersData & { cancelled: boolean }>(
      mcpUrl(slug, `/servers/${encodeURIComponent(name)}/logout`),
      {}
    ),
  setMcpSecret: (slug: string, name: string, value: string) =>
    putJson<McpServersData>(mcpUrl(slug, `/secrets/${encodeURIComponent(name)}`), { value }),
  mcpManifestRead: (slug: string) => fetchJson<EditableText>(mcpUrl(slug, "/manifest")),
  mcpManifestWrite: (slug: string, content: string, baseHash: string) =>
    putJson<McpServersData>(mcpUrl(slug, "/manifest"), { content, base_hash: baseHash }),
};
