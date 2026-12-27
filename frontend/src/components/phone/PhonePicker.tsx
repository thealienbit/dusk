import { useMemo, useState } from "react";
import { Check } from "lucide-react";
import { matchPaletteItems, paletteIcon, type PaletteItem } from "../CommandPalette";
import { PhoneSearchField } from "./PhoneSearchField";
import { PhoneSheet } from "./PhoneSheet";
import { phoneHint, phoneRow, phoneRowIcon } from "./styles";

interface PhonePickerProps {
  title: string;
  placeholder: string;
  items: PaletteItem[];
  loading: boolean;
  onClose: () => void;
}

/** The command palette's lists as a sheet, to switch project, repository or worktree. */
export function PhonePicker({ title, placeholder, items, loading, onClose }: PhonePickerProps) {
  const [query, setQuery] = useState("");
  const shown = useMemo(() => matchPaletteItems(items, query), [items, query]);
  const choose = (item: PaletteItem) => {
    onClose();
    item.onSelect();
  };

  return (
    <PhoneSheet label={title} onClose={onClose}>
      <h2 className="px-4 pb-2 text-[17px] font-semibold">{title}</h2>
      <div className="px-3 pb-2">
        <PhoneSearchField
          value={query}
          placeholder={placeholder}
          onChange={setQuery}
          onSubmit={() => {
            if (shown.length > 0) choose(shown[0]);
          }}
        />
      </div>
      {shown.length === 0 && (
        <p className="px-4 py-6 text-center text-sm text-neutral-500 dark:text-neutral-400">
          {loading ? "Loading…" : "No matches"}
        </p>
      )}
      {shown.map((item) => {
        const Icon = paletteIcon(item.icon);
        return (
          <button
            key={item.id}
            type="button"
            onClick={() => choose(item)}
            aria-current={item.current ? "true" : undefined}
            className={`${phoneRow} px-4 ${item.current ? "bg-neutral-200/60 dark:bg-neutral-900" : ""}`}
          >
            <Icon className={phoneRowIcon} />
            <span className="min-w-0 flex-1">
              <span className="block truncate">{item.title}</span>
              {item.subtitle && <span className={`block ${phoneHint}`}>{item.subtitle}</span>}
            </span>
            {item.current ? (
              <Check className="h-5 w-5 shrink-0" />
            ) : (
              item.badge && (
                <span className="shrink-0 text-[13px] text-neutral-500 dark:text-neutral-400">
                  {item.badge}
                </span>
              )
            )}
          </button>
        );
      })}
    </PhoneSheet>
  );
}
