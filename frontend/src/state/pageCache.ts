import { api, ApiError, type PageData } from "../api";

const MAX_PAGES = 100;
const MAX_PRELOADS = 2;

interface CachedPage {
  page: PageData;
  /** The project's docs version when the request for this copy began. */
  version: number;
}

interface PendingPage {
  request: Promise<PageData>;
  version: number;
}

/** Drawings autosave, so an old copy could overwrite newer work. */
function isDrawing(path: string): boolean {
  return path.endsWith(".excalidraw") || path.endsWith(".excalidraw.md");
}

/**
 * Docs pages kept in memory, so a visited page shows without waiting for the server.
 *
 * Any docs change outdates every page of the project, because one edit can change another
 * page's backlinks. Outdated copies can still be shown while a new one loads.
 */
export class PageCache {
  private readonly pages = new Map<string, CachedPage>();
  private readonly pending = new Map<string, PendingPage>();
  private readonly versions = new Map<string, number>();
  private readonly revisions = new Map<string, string>();
  private preloads = 0;

  constructor(
    private readonly fetchPage: (slug: string, path: string) => Promise<PageData>,
    private readonly maxPages = MAX_PAGES
  ) {}

  /** The last known copy of a page, possibly outdated. */
  peek(slug: string, path: string): PageData | undefined {
    const key = this.key(slug, path);
    const cached = this.pages.get(key);
    if (!cached) return undefined;
    // Map order doubles as recency: the first key is the least recently used
    this.pages.delete(key);
    this.pages.set(key, cached);
    return cached.page;
  }

  /** Fetch the current page, joining a request already under way unless docs changed since. */
  load(slug: string, path: string): Promise<PageData> {
    const key = this.key(slug, path);
    const version = this.version(slug);
    const pending = this.pending.get(key);
    if (pending?.version === version) return pending.request;

    const request = this.fetchPage(slug, path)
      .then(
        (page) => {
          this.store(key, page, version);
          return page;
        },
        (err: unknown) => {
          if (err instanceof ApiError && err.status === 404) this.pages.delete(key);
          throw err;
        }
      )
      .finally(() => {
        if (this.pending.get(key)?.request === request) this.pending.delete(key);
      });
    this.pending.set(key, { request, version });
    return request;
  }

  /** Fetch a page the user may open next. Skipped when it is current, loading, or a drawing. */
  preload(slug: string, path: string): void {
    const key = this.key(slug, path);
    const version = this.version(slug);
    if (
      isDrawing(path) ||
      this.preloads >= MAX_PRELOADS ||
      this.pages.get(key)?.version === version ||
      this.pending.get(key)?.version === version
    ) {
      return;
    }
    this.preloads += 1;
    this.load(slug, path)
      .catch(() => {
        // Opening the page reports the error
      })
      .finally(() => {
        this.preloads -= 1;
      });
  }

  /** Mark every page of a project as outdated. */
  invalidate(slug: string): void {
    this.versions.set(slug, this.version(slug) + 1);
  }

  /** Record the docs revision the server reports. Returns true, and invalidates, if it changed. */
  syncRevision(slug: string, revision: string): boolean {
    const previous = this.revisions.get(slug);
    this.revisions.set(slug, revision);
    if (previous === undefined || previous === revision) return false;
    this.invalidate(slug);
    return true;
  }

  private key(slug: string, path: string): string {
    return `${slug}:${path}`;
  }

  private version(slug: string): number {
    return this.versions.get(slug) ?? 0;
  }

  private store(key: string, page: PageData, version: number): void {
    if (page.is_excalidraw) return;
    // A slow response must not replace a copy requested after it
    const existing = this.pages.get(key);
    if (existing && existing.version > version) return;
    this.pages.delete(key);
    this.pages.set(key, { page, version });
    if (this.pages.size > this.maxPages) {
      this.pages.delete(this.pages.keys().next().value as string);
    }
  }
}

export const pageCache = new PageCache(api.page);
