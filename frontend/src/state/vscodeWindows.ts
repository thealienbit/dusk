import { ApiError } from "../api";

/** Each open worktree has its own VS Code window, shown in an iframe. */
export interface VSCodeFrame {
  /** Changes whenever the iframe has to load again. */
  id: number;
  key: string;
  repo: string;
  worktree?: string;
  /** The server's id for the window; null until the server is ready for it. */
  window: string | null;
  src: string | null;
  loaded: boolean;
  error: string | null;
}

export interface VSCodeOpened {
  window: string;
  folder: string;
  file: string | null;
}

export interface VSCodeApi {
  open: (target: {
    repo: string;
    worktree?: string;
    path?: string;
    window?: string;
  }) => Promise<VSCodeOpened>;
  close: (window: string, keepalive: boolean) => Promise<unknown>;
  restart: () => Promise<unknown>;
}

export interface VSCodeState {
  frames: readonly VSCodeFrame[];
  currentKey: string | null;
  restarting: boolean;
}

/** Loading VS Code again takes seconds, so the last few worktrees stay open. */
export const MAX_WINDOWS = 3;
/** VS Code backs up unsaved text about a second after typing, and a closed iframe cannot. */
export const BACKUP_MS = 2000;
export const RETRY_MS = 300;

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export function windowKey(repo: string, worktree?: string): string {
  return `${repo}::${worktree || "default"}`;
}

/** The address that makes VS Code load a folder, with a file already open. */
export function frameUrl(opened: VSCodeOpened, host: string): string {
  let url = `/api/vscode/?folder=${encodeURIComponent(opened.folder)}`;
  if (opened.file) {
    const path = opened.file.split("/").map(encodeURIComponent).join("/");
    const payload = JSON.stringify([["openFile", `vscode-remote://${host}${path}`]]);
    url += `&payload=${encodeURIComponent(payload)}`;
  }
  return url;
}

/** Keeps the VS Code windows of one project, and opens files in the right one. */
export class VSCodeWindows {
  private state: VSCodeState = { frames: [], currentKey: null, restarting: false };
  private listeners = new Set<() => void>();
  private nextId = 1;
  /** Window keys, the most recently shown last. */
  private recent: string[] = [];
  /** The file each window should open next. Only the newest click counts. */
  private wanted = new Map<string, string>();
  private sending = new Set<string>();
  private trimTimer: ReturnType<typeof setTimeout> | undefined;

  constructor(
    private readonly api: VSCodeApi,
    private readonly host: string,
    private readonly onProblem: (message: string) => void
  ) {}

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  getState = (): VSCodeState => this.state;

  /** Show a worktree's window, starting it if needed, and open a file in it if one is given. */
  show(repo: string, worktree?: string, path?: string): void {
    const key = windowKey(repo, worktree);
    this.recent = [...this.recent.filter((k) => k !== key), key];
    if (path) this.wanted.set(key, path);
    this.update({ currentKey: key });
    const frame = this.find(key);
    if (!frame || (frame.error && path)) void this.create(repo, worktree);
    else if (path) void this.send(key);
    this.trimLater();
  }

  retry(): void {
    const frame = this.find(this.state.currentKey);
    if (frame) void this.create(frame.repo, frame.worktree);
  }

  markLoaded(id: number): void {
    this.patch(id, { loaded: true });
  }

  /** Restart VS Code. Its windows cannot reconnect to the new one, so they load again. */
  async restart(): Promise<void> {
    if (this.state.restarting) return;
    this.update({ restarting: true });
    await sleep(BACKUP_MS);
    const before = this.state.frames;
    try {
      await this.api.restart();
    } catch {
      // opening the window below fails with the same message, and shows it
    }
    // Closed meanwhile, such as by leaving the project
    if (!this.state.restarting) return;
    const current = before.find((f) => f.key === this.state.currentKey);
    this.update({ frames: [], restarting: false });
    if (current) this.show(current.repo, current.worktree);
  }

  /** Close every window. `keepalive` lets the requests outlive the page. */
  closeAll(keepalive = false): void {
    clearTimeout(this.trimTimer);
    const { frames } = this.state;
    this.wanted.clear();
    this.recent = [];
    this.update({ frames: [], currentKey: null, restarting: false });
    for (const frame of frames) this.closeOnServer(frame, keepalive);
  }

  private async create(repo: string, worktree?: string): Promise<void> {
    const key = windowKey(repo, worktree);
    const id = this.nextId++;
    const frame: VSCodeFrame = {
      id,
      key,
      repo,
      worktree,
      window: null,
      src: null,
      loaded: false,
      error: null,
    };
    // In the same place: an iframe that moves in the page loads again
    const { frames } = this.state;
    this.update({
      frames: this.find(key) ? frames.map((f) => (f.key === key ? frame : f)) : [...frames, frame],
    });
    const path = this.wanted.get(key);
    this.wanted.delete(key);
    try {
      const opened = await this.api.open({ repo, worktree, path });
      if (this.find(key)?.id !== id) {
        void this.api.close(opened.window, false).catch(() => {});
        return;
      }
      this.patch(id, { window: opened.window, src: frameUrl(opened, this.host) });
      void this.send(key);
    } catch (error) {
      this.patch(id, { error: error instanceof Error ? error.message : "VS Code did not start" });
    }
  }

  /** Open the wanted file in a window that exists, waiting while it loads. */
  private async send(key: string): Promise<void> {
    if (this.sending.has(key)) return;
    this.sending.add(key);
    try {
      for (;;) {
        const frame = this.find(key);
        const path = this.wanted.get(key);
        if (!frame?.window || !path) return;
        const { repo, worktree, window } = frame;
        try {
          await this.api.open({ repo, worktree, path, window });
          if (this.wanted.get(key) === path) this.wanted.delete(key);
        } catch (error) {
          if (this.find(key)?.window !== window) continue;
          const status = error instanceof ApiError ? error.status : 0;
          if (status === 409) {
            await sleep(RETRY_MS);
          } else if (status === 404) {
            void this.create(repo, worktree);
            return;
          } else {
            if (this.wanted.get(key) === path) this.wanted.delete(key);
            this.onProblem(error instanceof Error ? error.message : `Could not open ${path}`);
          }
        }
      }
    } finally {
      this.sending.delete(key);
    }
  }

  private trimLater(): void {
    if (this.state.frames.length <= MAX_WINDOWS) return;
    clearTimeout(this.trimTimer);
    this.trimTimer = setTimeout(() => {
      const extra = this.state.frames.length - MAX_WINDOWS;
      const oldest = new Set(this.recent.slice(0, Math.max(0, extra)));
      const closed = this.state.frames.filter((f) => oldest.has(f.key));
      this.recent = this.recent.filter((k) => !oldest.has(k));
      this.update({ frames: this.state.frames.filter((f) => !oldest.has(f.key)) });
      for (const frame of closed) {
        this.wanted.delete(frame.key);
        this.closeOnServer(frame, false);
      }
    }, BACKUP_MS);
  }

  private closeOnServer(frame: VSCodeFrame, keepalive: boolean): void {
    if (frame.window) void this.api.close(frame.window, keepalive).catch(() => {});
  }

  private find(key: string | null): VSCodeFrame | undefined {
    return this.state.frames.find((f) => f.key === key);
  }

  private patch(id: number, change: Partial<VSCodeFrame>): void {
    this.update({ frames: this.state.frames.map((f) => (f.id === id ? { ...f, ...change } : f)) });
  }

  private update(change: Partial<VSCodeState>): void {
    this.state = { ...this.state, ...change };
    for (const listener of this.listeners) listener();
  }
}
