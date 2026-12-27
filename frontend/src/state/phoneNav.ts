import { useCallback, useEffect, useRef } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import type { ProjectMode } from "../components/shell/ModeSwitch";

export type PhoneTab = "docs" | "code" | "agent" | "diagrams" | "more";
export type AgentScreen = "list" | "new" | "session";

/** What a project address shows on a phone. Paths are relative to the project's address. */
export type PhoneScreen = {
  tab: PhoneTab;
  /** Where the back button goes. Null on a tab's first screen. */
  parent: string | null;
} & (
  | { view: "page" }
  | { view: "browse"; mode: ProjectMode }
  | { view: "agent"; screen: AgentScreen }
  | { view: "more" }
);

const BROWSE_TABS: Record<ProjectMode, PhoneTab> = {
  docs: "docs",
  code: "code",
  diagrams: "diagrams",
  runtime: "more",
};

/** Each tab's first screen. */
export const TAB_ROOTS: Record<PhoneTab, string> = {
  docs: "browse/docs",
  code: "browse/code",
  agent: "agent",
  diagrams: "browse/diagrams",
  more: "more",
};

function isMode(value: string | undefined): value is ProjectMode {
  return value !== undefined && Object.hasOwn(BROWSE_TABS, value);
}

/** Read a path inside a project, such as "page/Home.md", as a phone screen. */
export function phoneScreen(path: string): PhoneScreen {
  const [first, second] = path.split("/").filter(Boolean);
  switch (first) {
    case "browse": {
      const mode = isMode(second) ? second : "docs";
      const tab = BROWSE_TABS[mode];
      return { view: "browse", mode, tab, parent: tab === "more" ? TAB_ROOTS.more : null };
    }
    case "agent":
      return second === "new" || second === "session"
        ? { view: "agent", screen: second, tab: "agent", parent: TAB_ROOTS.agent }
        : { view: "agent", screen: "list", tab: "agent", parent: null };
    case "more":
      return { view: "more", tab: "more", parent: null };
    case "page":
    case "search":
      return { view: "page", tab: "docs", parent: TAB_ROOTS.docs };
    case "code":
      return { view: "page", tab: "code", parent: TAB_ROOTS.code };
    case "diagrams":
      return { view: "page", tab: "diagrams", parent: TAB_ROOTS.diagrams };
    case "runtime":
      return { view: "page", tab: "more", parent: "browse/runtime" };
    case "agents":
      return { view: "page", tab: "more", parent: second ? "agents" : TAB_ROOTS.more };
    default:
      return { view: "page", tab: "more", parent: TAB_ROOTS.more };
  }
}

/**
 * Moving around a project on a phone. `base` is the project's address, and `path` the current
 * address inside it.
 */
export function usePhoneNavigation(base: string, path: string, screen: PhoneScreen) {
  const navigate = useNavigate();
  const { pathname, search } = useLocation();

  // The addresses visited, by their position in the browser's history, so going back to a list
  // does not add it to the history again
  const visitedRef = useRef<string[]>([]);
  // Where each tab was left
  const tabPathsRef = useRef<Partial<Record<PhoneTab, string>>>({});
  const baseRef = useRef(base);
  useEffect(() => {
    if (baseRef.current !== base) tabPathsRef.current = {};
    baseRef.current = base;
    visitedRef.current[historyIndex()] = pathname;
    if (path && path !== "agent/new") tabPathsRef.current[screen.tab] = path + search;
  }, [base, path, pathname, search, screen.tab]);

  const goTo = useCallback(
    (target: string, options?: { replace?: boolean }) => navigate(`${base}/${target}`, options),
    [navigate, base]
  );

  const { parent } = screen;
  const goBack = useCallback(() => {
    if (parent === null) return;
    const before = historyIndex() - 1;
    if (before >= 0 && visitedRef.current[before] === `${base}/${parent}`) navigate(-1);
    else goTo(parent, { replace: true });
  }, [navigate, goTo, base, parent]);

  /** Opens a tab where it was left. The open tab goes back to its first screen. */
  const selectTab = useCallback(
    (tab: PhoneTab) => {
      const target =
        tab === screen.tab ? TAB_ROOTS[tab] : (tabPathsRef.current[tab] ?? TAB_ROOTS[tab]);
      if (target !== path) goTo(target);
    },
    [goTo, path, screen.tab]
  );

  return { goTo, goBack, selectTab };
}

/** The router numbers the entries it adds to the browser's history. */
function historyIndex(): number {
  return (window.history.state as { idx?: number } | null)?.idx ?? 0;
}
