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
  cwd: string;
  cwd_label: string;
  cols: number;
  rows: number;
  alive: boolean;
  exit_code: number | null;
  created_at: string;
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
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  projects: () => fetchJson<{ projects: ProjectSummary[] }>("/api/projects"),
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
  pickFolder: () =>
    fetchJson<{ path: string | null; cancelled: boolean }>("/api/system/pick-folder", {
      method: "POST",
    }),
  terminalPresets: () =>
    fetchJson<{ presets: TerminalPreset[] }>("/api/terminals/presets"),
  listTerminals: (slug: string) =>
    fetchJson<{ project: string; sessions: TerminalSessionInfo[] }>(
      `/api/projects/${encodeURIComponent(slug)}/terminals`
    ),
  createTerminal: (
    slug: string,
    payload: { preset: string; cwd?: string; cols?: number; rows?: number }
  ) =>
    fetchJson<{ project: string; session: TerminalSessionInfo }>(
      `/api/projects/${encodeURIComponent(slug)}/terminals`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  deleteTerminal: (slug: string, sessionId: string) =>
    fetchJson<{ deleted: boolean; id: string }>(
      `/api/projects/${encodeURIComponent(slug)}/terminals/${encodeURIComponent(sessionId)}`,
      { method: "DELETE" }
    ),
};
