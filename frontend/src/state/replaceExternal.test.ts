import { describe, expect, it } from "vitest";
import type { RuntimeExternalRow } from "../api";
import {
  agreedProcesses,
  confirmLabel,
  notStartedNotice,
  notStoppedNotice,
  rowsToAsk,
} from "./replaceExternal";

function row(service: string, pid: number, stoppable = true): RuntimeExternalRow {
  return {
    service,
    port: 8080,
    optional: false,
    reason: `port 8080 is used by pid ${pid}`,
    container: null,
    stoppable,
    processes: [{ pid, started: 1000 + pid, command: "python -m http.server" }],
  };
}

describe("rowsToAsk", () => {
  it("asks `up` only about processes Dusk may stop", () => {
    expect(rowsToAsk("up", [row("api", 1), row("db", 2, false)]).map((r) => r.service)).toEqual(["api"]);
  });

  it("asks nothing when a restart or switch would be refused anyway", () => {
    expect(rowsToAsk("switch", [row("api", 1), row("db", 2, false)])).toEqual([]);
    expect(rowsToAsk("restart", [row("api", 1)])).toHaveLength(1);
  });
});

describe("agreedProcesses", () => {
  it("sends back only what the user ticked", () => {
    const rows = [row("api", 1), row("web", 2)];
    expect(agreedProcesses(rows, new Set(["web"]))).toEqual({ web: [{ pid: 2, started: 1002 }] });
    expect(agreedProcesses(rows, new Set())).toEqual({});
  });
});

describe("notStartedNotice", () => {
  const results = [
    { name: "api", action: "skipped_external", reason: "port 8080 is used by pid 1" },
    { name: "web", action: "started" },
  ];

  it("explains services that `up` could not start", () => {
    expect(notStartedNotice(results)).toBe("api was not started: port 8080 is used by pid 1");
  });

  it("stays quiet about services the user chose to skip", () => {
    expect(notStartedNotice(results, new Set(["api"]))).toBeNull();
  });

  it("lists what failed and what needed it", () => {
    const rows = [
      { name: "db", action: "failed", reason: "db start command exited with code 1" },
      { name: "extras", action: "skipped", reason: "missing source 'extras'" },
      { name: "api", action: "skipped", reason: "needs db, which failed" },
      { name: "web", action: "failed", reason: "Missing shared env file 'web.env'" },
      { name: "docs", action: "started" },
    ];
    expect(notStartedNotice(rows)?.split("\n")).toEqual([
      "db start command exited with code 1",
      "api was not started: needs db, which failed",
      "web failed: Missing shared env file 'web.env'",
    ]);
  });

  it("passes on why an optional service failed", () => {
    const failed = [{ name: "w", action: "failed_optional", reason: "w exited with code 3 after 0.4s" }];
    expect(notStartedNotice(failed)).toBe("w exited with code 3 after 0.4s");
  });
});

describe("notStoppedNotice", () => {
  it("names only what is still running", () => {
    const rows = [
      { name: "api", action: "stopped", notes: ["Stopped pids 1"] },
      { name: "web", action: "stop_failed", notes: ["Still running after SIGKILL: pids 7"] },
      { name: "db", action: "left_external", notes: ["Left alone: port 5432"] },
    ];
    expect(notStoppedNotice(rows)).toBe("web was not stopped: Still running after SIGKILL: pids 7");
    expect(notStoppedNotice(rows.slice(0, 1))).toBeNull();
  });
});

describe("confirmLabel", () => {
  it("says what the button will do", () => {
    expect(confirmLabel("up", 0)).toBe("Start the others");
    expect(confirmLabel("up", 1)).toBe("Stop and start");
    expect(confirmLabel("restart", 1)).toBe("Stop and restart");
  });
});
