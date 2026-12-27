import { Terminal } from "lucide-react";
import { useProjectHistory } from "../../pages/ProjectLayout";
import { phoneIconButton, phoneMainButton } from "./styles";

interface PhoneAskButtonProps {
  /** The page, file or drawing to mention in the prompt. */
  path: string;
  label: string;
  /** Shows the label, instead of only an icon. */
  wide?: boolean;
}

/** Opens the agent with the path of what is on screen in the prompt box. */
export function PhoneAskButton({ path, label, wide = false }: PhoneAskButtonProps) {
  const { askAgent } = useProjectHistory();
  return (
    <button
      type="button"
      onClick={() => askAgent(`${path} `, "Added to the prompt")}
      aria-label={wide ? undefined : label}
      className={wide ? `${phoneMainButton} min-w-0 flex-1` : phoneIconButton}
    >
      <Terminal className={wide ? "h-4 w-4 shrink-0" : "h-5 w-5"} />
      {wide && <span className="truncate">{label}</span>}
    </button>
  );
}
