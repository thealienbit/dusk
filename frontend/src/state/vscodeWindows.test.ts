import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { BACKUP_MS, RETRY_MS, VSCodeWindows, frameUrl, type VSCodeApi } from "./vscodeWindows";

type OpenCall = Parameters<VSCodeApi["open"]>[0];

/** `answer` can throw, as the server does while a window is loading or after it closed. */
function setup(answer: (call: OpenCall, n: number) => void | Promise<void> = () => {}) {
  const calls: OpenCall[] = [];
  const closed: string[] = [];
  const problems: string[] = [];
  let windows = 0;
  const api: VSCodeApi = {
    open: vi.fn(async (call: OpenCall) => {
      calls.push(call);
      await answer(call, calls.length);
      const folder = `/code/${call.repo}`;
      return {
        window: call.window ?? `w${++windows}`,
        folder,
        file: call.path ? `${folder}/${call.path}` : null,
      };
    }),
    close: vi.fn(async (window: string) => closed.push(window)),
    restart: vi.fn(async () => {}),
  };
  const store = new VSCodeWindows(api, "localhost:4173", (message) => problems.push(message));
  return { store, api, calls, closed, problems };
}

const settle = () => vi.advanceTimersByTimeAsync(0);
const keys = (store: VSCodeWindows) => store.getState().frames.map((f) => f.repo);

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

describe("frameUrl", () => {
  it("escapes the folder and the file", () => {
    const url = new URL(
      frameUrl({ window: "w", folder: "/a b/c&d", file: "/a b/c&d/x#1.py" }, "localhost:4173"),
      "http://localhost:4173"
    );
    expect(url.searchParams.get("folder")).toBe("/a b/c&d");
    expect(JSON.parse(url.searchParams.get("payload")!)).toEqual([
      ["openFile", "vscode-remote://localhost:4173/a%20b/c%26d/x%231.py"],
    ]);
  });
});

describe("VSCodeWindows", () => {
  it("opens the first file with the window, and later ones inside it", async () => {
    const { store, calls } = setup();
    store.show("api", undefined, "a.py");
    await settle();
    const { id, src } = store.getState().frames[0];
    expect(src).toContain("a.py");
    store.show("api", undefined, "b.py");
    await settle();
    expect(calls.map((c) => [c.path, c.window])).toEqual([["a.py", undefined], ["b.py", "w1"]]);
    expect(store.getState().frames[0]).toMatchObject({ id, src });
  });

  it("opens only the newest file picked while the window loads", async () => {
    let loading = true;
    const { store, calls } = setup((call) => {
      if (call.window && loading) throw new ApiError("loading", 409);
    });
    store.show("api");
    await settle();
    store.show("api", undefined, "a.py");
    await settle();
    store.show("api", undefined, "b.py");
    loading = false;
    await vi.advanceTimersByTimeAsync(RETRY_MS);
    await vi.advanceTimersByTimeAsync(RETRY_MS * 5);
    expect(calls.map((c) => c.path)).toEqual([undefined, "a.py", "b.py"]);
  });

  it("keeps a file picked before the window has an id", async () => {
    let ready = () => {};
    const { store, calls } = setup((_, n) =>
      n === 1 ? new Promise<void>((resolve) => (ready = resolve)) : undefined
    );
    store.show("api");
    store.show("api", undefined, "a.py");
    ready();
    await settle();
    expect(calls.map((c) => [c.path, c.window])).toEqual([[undefined, undefined], ["a.py", "w1"]]);
  });

  it("loads a new window with the file when the old one is gone", async () => {
    const { store } = setup((call) => {
      if (call.window === "w1") throw new ApiError("gone", 404);
    });
    store.show("api");
    await settle();
    const before = store.getState().frames[0].id;
    store.show("api", undefined, "a.py");
    await settle();
    expect(store.getState().frames).toHaveLength(1);
    expect(store.getState().frames[0].id).not.toBe(before);
    expect(store.getState().frames[0]).toMatchObject({ window: "w2" });
    expect(store.getState().frames[0].src).toContain("a.py");
  });

  it("reports a file that cannot be opened, and keeps the window", async () => {
    const { store, problems } = setup((call) => {
      if (call.path) throw new ApiError("File does not exist: a.py", 400);
    });
    store.show("api");
    await settle();
    store.show("api", undefined, "a.py");
    await settle();
    expect(problems).toEqual(["File does not exist: a.py"]);
    expect(store.getState().frames[0]).toMatchObject({ window: "w1", error: null });
  });

  it("shows why VS Code did not start, and can try again", async () => {
    const { store } = setup((_, n) => {
      if (n === 1) throw new ApiError("code-server is not installed", 400);
    });
    store.show("api");
    await settle();
    expect(store.getState().frames[0].error).toBe("code-server is not installed");
    store.retry();
    await settle();
    expect(store.getState().frames[0]).toMatchObject({ error: null, window: "w1" });
  });

  it("closes the window used longest ago, after time for a backup", async () => {
    const { store, closed } = setup();
    for (const repo of ["a", "b", "c", "a", "d"]) {
      store.show(repo);
      await settle();
    }
    expect(keys(store)).toEqual(["a", "b", "c", "d"]);
    await vi.advanceTimersByTimeAsync(BACKUP_MS);
    expect(keys(store)).toEqual(["a", "c", "d"]);
    expect(closed).toEqual(["w2"]);
  });

  it("closes a window that becomes ready after the project was left", async () => {
    let ready = () => {};
    const { store, closed } = setup(() => new Promise<void>((resolve) => (ready = resolve)));
    store.show("api");
    store.closeAll();
    ready();
    await settle();
    expect(closed).toEqual(["w1"]);
    expect(store.getState().frames).toEqual([]);
  });

  it("restarts after time for a backup, and loads only the current worktree", async () => {
    const { store, api } = setup();
    store.show("a");
    store.show("b");
    await settle();
    void store.restart();
    await vi.advanceTimersByTimeAsync(BACKUP_MS - 1);
    expect(api.restart).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(keys(store)).toEqual(["b"]);
    expect(store.getState()).toMatchObject({ restarting: false, frames: [{ window: "w3" }] });
  });
});
