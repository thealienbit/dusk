import { describe, expect, it } from "vitest";
import type { BackgroundAgentRun, WorktreeInfo } from "../api";
import { changedSettings, folderOptions, runTime } from "./backgroundAgents";

const form = { name: "Docs", description: "", instructions: "Update docs.", cli: "claude", folder: "/gone" };

describe("changedSettings", () => {
  it("leaves out what the user did not change", () => {
    expect(changedSettings(form, { ...form, description: "Keeps docs current" })).toEqual({
      description: "Keeps docs current",
    });
    expect(changedSettings(form, { ...form })).toEqual({});
  });

  it("keeps a setting the user emptied", () => {
    expect(changedSettings({ ...form, description: "Old" }, form)).toEqual({ description: "" });
  });
});

describe("folderOptions", () => {
  it("offers the vault, and each repository with its worktrees", () => {
    const folder = (path: string, branch: string | null, is_main: boolean): WorktreeInfo => ({
      path,
      branch,
      is_main,
      name: path.slice(1),
      head: "abc1234",
      detached: branch === null,
      bare: false,
    });
    const repos = { app: [folder("/app", "main", true), folder("/fix", "fix", false), folder("/old", null, false)] };
    expect(folderOptions(repos).map(({ value, label }) => `${value} ${label}`)).toEqual([
      "vault The project's docs",
      "/app app",
      "/fix app:fix",
      "/old app:old",
    ]);
  });
});

describe("runTime", () => {
  const run: BackgroundAgentRun = {
    id: 1,
    status: "stopped",
    summary: "",
    running: false,
    terminal_id: null,
    resumable: true,
    started_at: "2026-12-24T10:00:00Z",
    ended_at: null,
  };

  it("does not invent an end", () => {
    expect(runTime({ ...run, running: true })).toMatch(/^Started /);
    expect(runTime({ ...run, ended_at: "2026-12-24T11:00:00Z" })).toMatch(/^Ended /);
    expect(runTime(run)).toMatch(/^Started /);
  });
});
