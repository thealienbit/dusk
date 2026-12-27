import { Bot, PenTool, Rocket, ShieldCheck, Sparkles, type LucideIcon } from "lucide-react";
import { designAgentPrompt, setupPrompt } from "../state/agentPrompts";

export interface QuickAction {
  id: string;
  label: string;
  icon: LucideIcon;
  prompt: string;
}

/** Ready-made prompts for a project, offered next to an agent's prompt box. */
export function agentQuickActions(slug: string, projectName: string): QuickAction[] {
  return [
    {
      id: "setup",
      label: "Setup Dusk",
      icon: Rocket,
      prompt: setupPrompt(slug, projectName),
    },
    {
      id: "bootstrap",
      label: "Bootstrap docs",
      icon: Sparkles,
      prompt: `Use Dusk MCP (select_project "${slug}") to inspect the source repository and bootstrap the initial systems/, reference/, and decisions/ docs for "${projectName}", then run audit().`,
    },
    {
      id: "drift",
      label: "Audit & close drift",
      icon: ShieldCheck,
      prompt: `Run refresh_queue() for project "${slug}" via Dusk MCP, inspect the tracked branch changes, update drifted pages and last_validated_commit, and verify audit() is clean.`,
    },
    {
      id: "diagram",
      label: "Generate diagram",
      icon: PenTool,
      prompt: `Use Dusk MCP diagram tools for project "${slug}" to build an Excalidraw architecture diagram, validate it with diagram_check(), and confirm it renders cleanly.`,
    },
    {
      id: "design-agent",
      label: "Design an agent",
      icon: Bot,
      prompt: designAgentPrompt(slug),
    },
  ];
}
