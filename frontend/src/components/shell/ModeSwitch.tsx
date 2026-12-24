import { Link } from "react-router-dom";
import { BookOpen, Code2, PenTool } from "lucide-react";

export type ProjectMode = "docs" | "code" | "runtime" | "diagrams";

/** Runtime is a mode too, but it is opened from the project menu. */
const SWITCH_MODES = [
  { id: "docs", label: "Docs", icon: BookOpen, keys: "Space d" },
  { id: "code", label: "Code", icon: Code2, keys: "Space c" },
  { id: "diagrams", label: "Diagrams", icon: PenTool, keys: "Space x" },
] as const;

interface ModeSwitchProps {
  mode: ProjectMode;
  hrefs: Record<ProjectMode, string>;
}

/** Switches between Docs, Code and Diagrams. Shows only icons in a narrow window. */
export function ModeSwitch({ mode, hrefs }: ModeSwitchProps) {
  return (
    <nav
      aria-label="Mode"
      className="flex shrink-0 gap-0.5 rounded-lg bg-neutral-200/70 p-0.5 dark:bg-neutral-900"
    >
      {SWITCH_MODES.map(({ id, label, icon: Icon, keys }) => (
        <Link
          key={id}
          to={hrefs[id]}
          title={`${label} (${keys})`}
          aria-label={label}
          aria-current={mode === id ? "true" : undefined}
          className={`flex h-6 items-center justify-center rounded-md px-2 text-xs font-medium transition lg:px-2.5 ${
            mode === id
              ? "bg-white text-neutral-950 shadow-2xs dark:bg-neutral-800 dark:text-neutral-50"
              : "text-neutral-500 hover:text-neutral-900 dark:text-neutral-400 dark:hover:text-neutral-100"
          }`}
        >
          <Icon className="h-3.5 w-3.5 lg:hidden" />
          <span className="hidden lg:inline">{label}</span>
        </Link>
      ))}
    </nav>
  );
}
