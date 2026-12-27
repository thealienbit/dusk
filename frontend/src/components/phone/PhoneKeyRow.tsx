import { useState } from "react";
import { CornerDownLeft, Ellipsis } from "lucide-react";
import type { AgentProfile } from "../../state/agentProfiles";
import { phoneKeyData, phoneKeys, type PhoneKey } from "../../state/phoneKeys";
import type { XtermHandle } from "../XtermPane";

const keyButton =
  "flex h-10 min-w-0 flex-1 items-center justify-center rounded-[9px] border border-neutral-200 bg-neutral-50 font-mono text-sm font-medium text-neutral-700 active:bg-neutral-200 disabled:opacity-40 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-200 dark:active:bg-neutral-700";

interface PhoneKeyRowProps {
  /** Null for a terminal without a prompt box, such as a shell. */
  profile: AgentProfile | null;
  terminal: () => XtermHandle | null;
  disabled: boolean;
}

/** Sends keys that a phone's keyboard does not have, without opening that keyboard. */
export function PhoneKeyRow({ profile, terminal, disabled }: PhoneKeyRowProps) {
  const [showMore, setShowMore] = useState(false);
  const { main, more } = phoneKeys(profile);

  const button = (key: PhoneKey) => (
    <button
      key={key.label}
      type="button"
      disabled={disabled}
      aria-label={key.title}
      // Keep focus, and with it the on-screen keyboard, as it is
      onMouseDown={(e) => e.preventDefault()}
      onClick={() => {
        const handle = terminal();
        handle?.sendKeys(phoneKeyData(key, handle.applicationCursorKeys()));
      }}
      className={keyButton}
    >
      {key.title === "Enter" ? <CornerDownLeft className="h-4 w-4" /> : key.label}
    </button>
  );

  return (
    <div
      className={`shrink-0 space-y-1.5 border-t border-neutral-200 bg-white px-2 pt-1.5 dark:border-neutral-800 dark:bg-neutral-950 ${
        profile ? "" : "pb-2" // the prompt box below has its own space
      }`}
    >
      {showMore && <div className="flex gap-1.5">{more.map(button)}</div>}
      <div className="flex gap-1.5">
        {main.map(button)}
        <button
          type="button"
          aria-label="More keys"
          aria-expanded={showMore}
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => setShowMore((s) => !s)}
          className={`${keyButton} ${showMore ? "bg-neutral-200 dark:bg-neutral-700" : ""}`}
        >
          <Ellipsis className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
