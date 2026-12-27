import { useRef, useState, type ReactNode } from "react";
import {
  Ellipsis,
  FileText,
  Keyboard,
  Pencil,
  Play,
  RotateCcw,
  Square,
  Trash2,
} from "lucide-react";
import type { BackgroundAgent } from "../../api";
import { useProjectHistory } from "../../pages/ProjectLayout";
import { agentProfile } from "../../state/agentProfiles";
import { runTime } from "../../state/backgroundAgents";
import { usePromptDrafts } from "../../state/promptDrafts";
import { PastRuns, RunLine, StatusBadge } from "../AgentRuns";
import { PhoneFooterActions, PhoneHeaderActions } from "../shell/TopBar";
import { PhoneSheet } from "./PhoneSheet";
import { PhoneTerminal, type PhoneTerminalHandle } from "./PhoneTerminal";
import {
  phoneButton,
  phoneGroup,
  phoneIconButton,
  phoneMainButton,
  phoneRow,
  phoneRowIcon,
} from "./styles";

type AgentAction = "run" | "stop" | "resume";

interface PhoneAutonomousAgentProps {
  slug: string;
  agent: BackgroundAgent;
  /** The name of the CLI that runs it. */
  label: string;
  /** What Dusk is doing with it now. */
  action: AgentAction | null;
  failure: string | null;
  onControl: (action: AgentAction) => void;
  onEdit: () => void;
  onDelete: () => Promise<void>;
  /** Goes back to the instructions that come with Dusk. Nothing if they were not edited. */
  resetButton: ReactNode;
}

/** An autonomous agent on a phone: its last run fills the screen, or its instructions do. */
export function PhoneAutonomousAgent({
  slug,
  agent,
  label,
  action,
  failure,
  onControl,
  onEdit,
  onDelete,
  resetButton,
}: PhoneAutonomousAgentProps) {
  const { projectName } = useProjectHistory();
  const { drafts, updateDraft } = usePromptDrafts();
  const terminalRef = useRef<PhoneTerminalHandle | null>(null);
  const [sheet, setSheet] = useState<"menu" | "about" | "delete" | null>(null);
  const [deleting, setDeleting] = useState(false);
  const { run } = agent;
  const running = run?.running ?? false;
  const terminalId = run?.terminal_id;
  const closeSheet = () => setSheet(null);

  const controls = (
    <>
      {running && (
        <button
          type="button"
          disabled={action !== null}
          onClick={() => onControl("stop")}
          className={phoneButton}
        >
          <Square className="h-4 w-4" />
          {action === "stop" ? "Stopping…" : "Stop"}
        </button>
      )}
      {run?.resumable && (
        <button
          type="button"
          disabled={action !== null}
          onClick={() => onControl("resume")}
          className={phoneButton}
        >
          <RotateCcw className="h-4 w-4" />
          {action === "resume" ? "Resuming…" : "Resume"}
        </button>
      )}
      {/* A finished agent can run again while its session is still open */}
      {(!running || run?.status === "done") && (
        <button
          type="button"
          disabled={action !== null}
          onClick={() => onControl("run")}
          className={phoneMainButton}
        >
          <Play className="h-4 w-4" />
          {action === "run" ? "Starting…" : "Run"}
        </button>
      )}
    </>
  );

  const about = (
    <>
      {agent.description && (
        <p className="text-[15px] text-neutral-600 dark:text-neutral-300">{agent.description}</p>
      )}
      {!agent.folder_exists && (
        <p className="text-sm text-amber-800 dark:text-amber-300">
          Its folder is missing: <span className="font-mono break-all">{agent.folder}</span>
        </p>
      )}
      {run && <RunLine run={run} />}
      <section className="space-y-2">
        <h2 className="text-sm font-semibold">Instructions</h2>
        {resetButton}
        <pre className="rounded-xl border border-neutral-200 bg-white px-3.5 py-3 font-mono text-[13px] leading-relaxed [overflow-wrap:anywhere] whitespace-pre-wrap dark:border-neutral-800 dark:bg-neutral-900">
          {agent.instructions}
        </pre>
      </section>
      {run && <PastRuns slug={slug} agentId={agent.id} latest={run} />}
    </>
  );

  return (
    <>
      <PhoneHeaderActions>
        <button
          type="button"
          onClick={() => setSheet("menu")}
          aria-label="Agent menu"
          className={phoneIconButton}
        >
          <Ellipsis className="h-5 w-5" />
        </button>
      </PhoneHeaderActions>

      {failure && (
        <p
          role="alert"
          className="shrink-0 bg-rose-50 px-4 py-2.5 text-sm [overflow-wrap:anywhere] whitespace-pre-line text-rose-700 dark:bg-rose-950/30 dark:text-rose-300"
        >
          {failure}
        </p>
      )}

      {run && terminalId ? (
        <>
          <div className="flex shrink-0 items-center gap-2 border-b border-neutral-200 py-2 pr-3 pl-4 dark:border-neutral-800">
            <div role="status" className="min-w-0 flex-1 text-[13px] leading-[18px]">
              <p className="flex flex-wrap items-center gap-x-2">
                <StatusBadge status={run.status} />
                <span className="text-neutral-500 dark:text-neutral-400">{runTime(run)}</span>
              </p>
              {run.summary && (
                <p className="mt-0.5 line-clamp-2 [overflow-wrap:anywhere]">{run.summary}</p>
              )}
            </div>
            {running && controls}
          </div>
          <PhoneTerminal
            key={terminalId}
            ref={terminalRef}
            slug={slug}
            projectName={projectName}
            terminalId={terminalId}
            alive={running}
            profile={running ? agentProfile(agent.cli, label) : null}
            draft={drafts[terminalId] ?? ""}
            onDraftChange={(update) => updateDraft(terminalId, update)}
          />
        </>
      ) : (
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4">{about}</div>
      )}

      {/* While it runs, the prompt box is at the bottom and these are next to its status */}
      {!running && (
        <PhoneFooterActions>
          <div className="flex min-w-0 flex-1 gap-2 *:flex-1">{controls}</div>
        </PhoneFooterActions>
      )}

      {sheet === "menu" && (
        <PhoneSheet label={agent.name} onClose={closeSheet}>
          <div className={phoneGroup}>
            {terminalId && (
              <button type="button" onClick={() => setSheet("about")} className={phoneRow}>
                <FileText className={phoneRowIcon} />
                Instructions and past runs
              </button>
            )}
            {terminalId && running && (
              <button
                type="button"
                onClick={() => terminalRef.current?.typeInTerminal(closeSheet)}
                className={phoneRow}
              >
                <Keyboard className={phoneRowIcon} />
                Type in the terminal
              </button>
            )}
            <button type="button" onClick={onEdit} className={phoneRow}>
              <Pencil className={phoneRowIcon} />
              Edit
            </button>
            {!agent.predefined && (
              <button
                type="button"
                disabled={running || action !== null}
                onClick={() => setSheet("delete")}
                className={`${phoneRow} text-rose-700 dark:text-rose-400`}
              >
                <Trash2 className="h-[18px] w-[18px] shrink-0" />
                <span className="flex-1">Delete</span>
                {running && <span className="text-sm text-neutral-500">Stop it first</span>}
              </button>
            )}
          </div>
        </PhoneSheet>
      )}

      {sheet === "about" && (
        <PhoneSheet label="Instructions and past runs" onClose={closeSheet}>
          <div className="space-y-4 px-4">{about}</div>
        </PhoneSheet>
      )}

      {sheet === "delete" && (
        <PhoneSheet label={`Delete ${agent.name}`} onClose={closeSheet}>
          <div className="space-y-3 px-4">
            <p className="text-base">Delete {agent.name}? Its instructions can't be recovered.</p>
            <div className="flex gap-2">
              <button type="button" onClick={closeSheet} className={`${phoneButton} flex-1`}>
                Keep
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={() => {
                  setDeleting(true);
                  void onDelete().finally(() => {
                    setDeleting(false);
                    closeSheet();
                  });
                }}
                className="min-h-11 flex-1 rounded-xl bg-rose-600 px-4 text-[15px] font-medium text-white disabled:opacity-40"
              >
                {deleting ? "Deleting…" : "Delete"}
              </button>
            </div>
          </div>
        </PhoneSheet>
      )}
    </>
  );
}
