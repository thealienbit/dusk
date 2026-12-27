import { useState, type ReactNode } from "react";
import { Search } from "lucide-react";
import { PhoneHeader } from "./PhoneHeader";
import { PhoneSearchField } from "./PhoneSearchField";
import { phoneHeaderBar, phoneIconButton } from "./styles";

interface PhoneBrowseProps {
  title: string;
  subtitle?: string;
  onBack?: () => void;
  search: {
    value: string;
    placeholder: string;
    onChange: (value: string) => void;
    onSubmit: () => void;
  };
  /** Choices that take the title's place, such as the repository. Search is then a button. */
  pickers?: ReactNode;
  /** Where the list puts its own buttons, at the right end of the header. */
  actions: ReactNode;
  /** The list, which scrolls on its own. */
  children: ReactNode;
}

/** The first screen of Docs, Code, Diagrams and Runtime on a phone: a search box and a list. */
export function PhoneBrowse({
  title,
  subtitle,
  onBack,
  search,
  pickers,
  actions,
  children,
}: PhoneBrowseProps) {
  const [searchOpen, setSearchOpen] = useState(false);
  const showsSearch = !pickers || searchOpen || search.value !== "";

  return (
    <>
      {pickers ? (
        <header className={`${phoneHeaderBar} gap-2 pr-1 pl-3`}>
          <h1 className="sr-only">{title}</h1>
          <div className="flex min-w-0 flex-1 items-center gap-2">{pickers}</div>
          <button
            type="button"
            onClick={() => {
              setSearchOpen(!showsSearch);
              if (showsSearch) search.onChange("");
            }}
            aria-label={showsSearch ? "Close search" : search.placeholder}
            aria-pressed={showsSearch}
            className={phoneIconButton}
          >
            <Search className="h-5 w-5" />
          </button>
          {actions}
        </header>
      ) : (
        <PhoneHeader title={title} subtitle={subtitle} onBack={onBack}>
          {actions}
        </PhoneHeader>
      )}
      {showsSearch && (
        <div className="shrink-0 px-3 pt-2.5 pb-1.5">
          <PhoneSearchField {...search} autoFocus={searchOpen} />
        </div>
      )}
      <div className="flex min-h-0 flex-1 flex-col">{children}</div>
    </>
  );
}
