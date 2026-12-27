import { RefreshCw, Server, Sparkles } from "lucide-react";
import { dispatchDuskCommand } from "../keybindings";
import { usePhoneLayout } from "../state/phoneLayout";
import { useRuntimeWorkspace } from "../state/runtimeWorkspace";
import { touchButton } from "./phone/styles";

/** Shown instead of the services while a project has no runtime.yaml. */
export function RuntimeSetup() {
  const { slug, refresh } = useRuntimeWorkspace();
  const phone = usePhoneLayout();

  const insertScaffoldPrompt = () => {
    const text = `Inspect the linked source repositories for project "${slug}" and create _meta/runtime.yaml (using Dusk runtime manifest schema: shared envs/venvs, infra, and services with source, workdir, command, port, health_url, links). Then tell me which shared .env files to populate and the \`dusk run up\` command to start the stack.`;
    const send = () =>
      dispatchDuskCommand({
        type: "terminal:send",
        text,
        toast: "Inserted runtime manifest setup prompt",
      });
    if (phone) return send(); // this opens the agent itself
    dispatchDuskCommand({ type: "pane:focus", pane: "terminal" });
    window.setTimeout(send, 120);
  };

  return (
    <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
      <Server className="h-8 w-8 text-neutral-300 dark:text-neutral-700" />
      <h2 className="mt-3 text-sm font-semibold text-neutral-900 phone:text-base dark:text-neutral-100">
        No local runtime configured yet
      </h2>
      <p className="mt-1.5 max-w-md text-xs leading-relaxed text-neutral-500 phone:text-sm dark:text-neutral-400">
        Add <code className="font-mono">_meta/runtime.yaml</code> to your vault to declare
        services, shared <code className="font-mono">.env</code> files (stored locally under{" "}
        <code className="font-mono">~/.dusk/runtime/{slug}/env/</code>), and per-service git
        worktree switching.
      </p>
      <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
        <button
          type="button"
          onClick={insertScaffoldPrompt}
          className={`inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-neutral-800 dark:bg-solid dark:text-neutral-950 dark:hover:bg-solid-hover ${touchButton}`}
        >
          <Sparkles className="h-3.5 w-3.5" />
          Ask Agent to Scaffold runtime.yaml
        </button>
        <button
          type="button"
          onClick={refresh}
          className={`inline-flex items-center gap-1.5 rounded-lg border border-neutral-200 bg-white px-3 py-2 text-xs font-medium text-neutral-700 transition hover:bg-neutral-50 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:bg-neutral-800 ${touchButton}`}
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Re-check
        </button>
      </div>
    </div>
  );
}
