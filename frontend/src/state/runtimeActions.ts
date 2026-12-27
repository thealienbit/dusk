import { useMemo } from "react";
import { api } from "../api";
import { notStartedNotice, notStoppedNotice } from "./replaceExternal";
import { useRuntimeWorkspace } from "./runtimeWorkspace";

/** What a user can do to a project's services. Each one shows its result in the runtime state. */
export function useRuntimeActions() {
  const { slug, runAction, runReplacing } = useRuntimeWorkspace();
  return useMemo(
    () => ({
      up: () =>
        void runReplacing({
          key: "up",
          command: "up",
          run: async (replace, declined) => {
            const res = await api.runtimeUp(slug, { replace });
            const notice = notStartedNotice([...res.infra, ...res.services], declined);
            return { status: res.status, notice };
          },
        }),
      down: (includeInfra: boolean) =>
        void runAction(includeInfra ? "down-infra" : "down", async () => {
          const res = await api.runtimeDown(slug, includeInfra);
          return { status: res.status, notice: notStoppedNotice([...res.services, ...res.infra]) };
        }),
      /** Also starts a service that is down. */
      restart: (service: string) =>
        void runReplacing({
          key: `restart:${service}`,
          command: "restart",
          service,
          run: async (replace) => {
            const res = await api.runtimeRestart(slug, service, replace);
            return { status: res.status, notice: notStartedNotice([res.start]) };
          },
        }),
      stop: (service: string) =>
        void runAction(`stop:${service}`, () => api.runtimeStop(slug, service)),
      switchWorktree: (service: string, worktree: string, group = false) =>
        void runReplacing({
          key: `switch:${service}`,
          command: "switch",
          service,
          includeGroup: group,
          run: async (replace) => {
            const res = await api.runtimeSwitch(slug, service, {
              worktree,
              include_group: group,
              replace,
            });
            return { status: res.status, notice: notStartedNotice(res.switched) };
          },
        }),
      createMissingEnvs: () => void runAction("init-env", () => api.runtimeEnvsInit(slug)),
    }),
    [slug, runAction, runReplacing]
  );
}
