import { Link } from "react-router-dom";
import { ChevronRight, Layers, Moon, Server, Settings, Sun } from "lucide-react";
import { useTheme } from "../../theme";
import { PROJECT_PAGES } from "../shell/ProjectMenu";
import { PhoneHeader } from "./PhoneHeader";
import { phoneButton, phoneGroup, phoneLabel, phoneRow, phoneRowIcon } from "./styles";

interface PhoneMoreProps {
  projectName: string;
  /** The project's address, which the pages' addresses start with. */
  base: string;
  sourceCount: number;
  servicesUp: number;
  onSwitchProject: () => void;
}

/** The More tab: every page without a tab of its own. */
export function PhoneMore({
  projectName,
  base,
  sourceCount,
  servicesUp,
  onSwitchProject,
}: PhoneMoreProps) {
  const { theme, toggle } = useTheme();
  const next = <ChevronRight className="h-4 w-4 shrink-0 text-neutral-400" />;
  const value = "shrink-0 text-[15px] text-neutral-500 dark:text-neutral-400";

  return (
    <>
      <PhoneHeader title={projectName}>
        <button type="button" onClick={onSwitchProject} className={`${phoneButton} px-3`}>
          <Layers className="h-4 w-4" />
          Switch project
        </button>
      </PhoneHeader>
      <div className="min-h-0 flex-1 overflow-y-auto bg-neutral-50 pt-4 pb-6 dark:bg-neutral-950">
        <div className={phoneGroup}>
          <Link to={`${base}/browse/runtime`} className={phoneRow}>
            <Server className={phoneRowIcon} />
            <span className="flex-1">Runtime</span>
            {servicesUp > 0 && (
              <span className="shrink-0 rounded-full bg-emerald-50 px-2.5 py-0.5 text-[13px] font-medium text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300">
                {servicesUp} up
              </span>
            )}
            {next}
          </Link>
        </div>

        <h2 className={phoneLabel}>Project</h2>
        <div className={phoneGroup}>
          {PROJECT_PAGES.map(({ path, label, icon: Icon }) => (
            <Link key={path} to={`${base}/${path}`} className={phoneRow}>
              <Icon className={phoneRowIcon} />
              <span className="flex-1">{label}</span>
              {path === "sources" && <span className={value}>{sourceCount}</span>}
              {next}
            </Link>
          ))}
        </div>

        <h2 className={phoneLabel}>Dusk</h2>
        <div className={phoneGroup}>
          <Link to="/settings" className={phoneRow}>
            <Settings className={phoneRowIcon} />
            <span className="flex-1">Settings</span>
            {next}
          </Link>
          <button type="button" onClick={toggle} className={phoneRow}>
            {theme === "light" ? (
              <Sun className={phoneRowIcon} />
            ) : (
              <Moon className={phoneRowIcon} />
            )}
            <span className="flex-1">Theme</span>
            <span className={value}>{theme === "light" ? "Light" : "Dark"}</span>
          </button>
        </div>
      </div>
    </>
  );
}
