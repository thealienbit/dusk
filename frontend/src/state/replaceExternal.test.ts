import { describe, expect, it } from "vitest";
import type { RuntimeExternalRow } from "../api";
import { agreedProcesses, confirmLabel, rowsToAsk, skippedNotice } from "./replaceExternal";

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

describe("skippedNotice", () => {
  const results = [
    { name: "api", action: "skipped_external", reason: "port 8080 is used by pid 1" },
    { name: "web", action: "started" },
  ];

  it("explains services that `up` could not start", () => {
    expect(skippedNotice(results, new Set())).toBe("api was not started: port 8080 is used by pid 1");
  });

  it("stays quiet about services the user chose to skip", () => {
    expect(skippedNotice(results, new Set(["api"]))).toBeNull();
  });
});

describe("confirmLabel", () => {
  it("says what the button will do", () => {
    expect(confirmLabel("up", 0)).toBe("Start the others");
    expect(confirmLabel("up", 1)).toBe("Stop and start");
    expect(confirmLabel("restart", 1)).toBe("Stop and restart");
  });
});
