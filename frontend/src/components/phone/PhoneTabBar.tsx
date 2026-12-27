import { BookOpen, Code2, Ellipsis, PenTool, Terminal, type LucideIcon } from "lucide-react";
import type { PhoneTab } from "../../state/phoneNav";

const TABS: { id: PhoneTab; label: string; icon: LucideIcon }[] = [
  { id: "docs", label: "Docs", icon: BookOpen },
  { id: "code", label: "Code", icon: Code2 },
  { id: "agent", label: "Agent", icon: Terminal },
  { id: "diagrams", label: "Diagrams", icon: PenTool },
  { id: "more", label: "More", icon: Ellipsis },
];

interface PhoneTabBarProps {
  current: PhoneTab;
  /** Shown as a dot on the Agent tab. */
  agentsRunning: boolean;
  onSelect: (tab: PhoneTab) => void;
}

/** Moves between the parts of a project on a phone. */
export function PhoneTabBar({ current, agentsRunning, onSelect }: PhoneTabBarProps) {
  return (
    <nav
      aria-label="Project"
      className="flex h-[60px] shrink-0 border-t border-neutral-200 bg-neutral-50 px-1 dark:border-neutral-800 dark:bg-neutral-950"
    >
      {TABS.map(({ id, label, icon: Icon }) => (
        <button
          key={id}
          type="button"
          onClick={() => onSelect(id)}
          aria-current={current === id ? "true" : undefined}
          className={`flex min-w-0 flex-1 flex-col items-center justify-center gap-1 text-[11.5px] ${
            current === id
              ? "font-semibold text-neutral-950 dark:text-neutral-50"
              : "text-neutral-500 dark:text-neutral-400"
          }`}
        >
          <span className="relative">
            <Icon className="h-[21px] w-[21px]" />
            {id === "agent" && agentsRunning && (
              <span className="absolute -top-0.5 -right-1.5 h-2 w-2 rounded-full bg-emerald-500" />
            )}
          </span>
          {label}
        </button>
      ))}
    </nav>
  );
}
