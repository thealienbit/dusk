import { beforeEach, describe, expect, it } from "vitest";
import { ApiError, type PageData } from "../api";
import { PageCache } from "./pageCache";

function makePage(path: string, content = ""): PageData {
  return {
    path,
    content,
    is_excalidraw: path.endsWith(".excalidraw.md"),
    frontmatter: null,
    links: [],
    backlinks: [],
    unresolved_links: [],
    link_map: {},
  };
}

interface Call {
  path: string;
  respond: (content?: string) => Promise<void>;
  fail: (err: Error) => Promise<void>;
}

let calls: Call[];

/** Records requests and lets each test decide when, and in which order, they finish. */
function fetchPage(_slug: string, path: string): Promise<PageData> {
  return new Promise((resolve, reject) => {
    const settled = () => new Promise<void>((done) => setTimeout(done, 0));
    calls.push({
      path,
      respond: (content) => {
        resolve(makePage(path, content));
        return settled();
      },
      fail: (err) => {
        reject(err);
        return settled();
      },
    });
  });
}

describe("PageCache", () => {
  let cache: PageCache;

  beforeEach(() => {
    calls = [];
    cache = new PageCache(fetchPage, 2);
  });

  async function visit(path: string, content = "", slug = "p") {
    const request = cache.load(slug, path);
    await calls[calls.length - 1].respond(content);
    return request;
  }

  it("shows a visited page at once and still refreshes it", async () => {
    expect(cache.peek("p", "a.md")).toBeUndefined();
    await visit("a.md", "old");
    expect(cache.peek("p", "a.md")?.content).toBe("old");

    await visit("a.md", "new");
    expect(calls).toHaveLength(2);
    expect(cache.peek("p", "a.md")?.content).toBe("new");
  });

  it("keeps projects apart", async () => {
    await visit("a.md", "one", "p");
    expect(cache.peek("q", "a.md")).toBeUndefined();
    cache.invalidate("q");
    cache.preload("p", "a.md");
    expect(calls).toHaveLength(1);
  });

  it("shares a request already under way", async () => {
    const first = cache.load("p", "a.md");
    const second = cache.load("p", "a.md");
    expect(calls).toHaveLength(1);
    await calls[0].respond("x");
    expect(await first).toBe(await second);
  });

  it("does not trust a response that began before a docs change", async () => {
    void cache.load("p", "a.md");
    cache.invalidate("p");
    void cache.load("p", "a.md");
    expect(calls).toHaveLength(2);

    await calls[1].respond("after");
    await calls[0].respond("before");
    expect(cache.peek("p", "a.md")?.content).toBe("after");
  });

  it("treats an early response as outdated when nothing newer exists", async () => {
    void cache.load("p", "a.md");
    cache.invalidate("p");
    await calls[0].respond("before");
    expect(cache.peek("p", "a.md")?.content).toBe("before");
    cache.preload("p", "a.md");
    expect(calls).toHaveLength(2);
  });

  it("drops the least recently used page", async () => {
    await visit("a.md");
    await visit("b.md");
    cache.peek("p", "a.md");
    await visit("c.md");
    expect(cache.peek("p", "b.md")).toBeUndefined();
    expect(cache.peek("p", "a.md")).toBeDefined();
    expect(cache.peek("p", "c.md")).toBeDefined();
  });

  it("never keeps or preloads drawings", async () => {
    await visit("Excalidraw/flow.excalidraw.md");
    expect(cache.peek("p", "Excalidraw/flow.excalidraw.md")).toBeUndefined();
    cache.preload("p", "Excalidraw/flow.excalidraw.md");
    cache.preload("p", "Excalidraw/flow.excalidraw");
    expect(calls).toHaveLength(1);
  });

  it("drops a deleted page but keeps one that failed for another reason", async () => {
    await visit("a.md", "kept");

    const offline = cache.load("p", "a.md");
    offline.catch(() => {});
    await calls[1].fail(new TypeError("Failed to fetch"));
    await expect(offline).rejects.toThrow("Failed to fetch");
    expect(cache.peek("p", "a.md")?.content).toBe("kept");

    const gone = cache.load("p", "a.md");
    gone.catch(() => {});
    await calls[2].fail(new ApiError("Not found", 404));
    await expect(gone).rejects.toThrow("Not found");
    expect(cache.peek("p", "a.md")).toBeUndefined();
  });

  it("preloads at most two pages at a time, and frees a slot after a failure", async () => {
    cache.preload("p", "a.md");
    cache.preload("p", "b.md");
    cache.preload("p", "c.md");
    expect(calls.map((c) => c.path)).toEqual(["a.md", "b.md"]);

    await calls[0].fail(new Error("boom"));
    cache.preload("p", "c.md");
    expect(calls.map((c) => c.path)).toEqual(["a.md", "b.md", "c.md"]);
  });

  it("skips preloading a current page until docs change", async () => {
    await visit("a.md");
    cache.preload("p", "a.md");
    expect(calls).toHaveLength(1);
    cache.invalidate("p");
    cache.preload("p", "a.md");
    expect(calls).toHaveLength(2);
  });

  it("detects changes missed while the connection was down", async () => {
    expect(cache.syncRevision("p", "r1")).toBe(false);
    await visit("a.md");
    expect(cache.syncRevision("p", "r1")).toBe(false);
    cache.preload("p", "a.md");
    expect(calls).toHaveLength(1);

    expect(cache.syncRevision("p", "r2")).toBe(true);
    cache.preload("p", "a.md");
    expect(calls).toHaveLength(2);
  });
});
