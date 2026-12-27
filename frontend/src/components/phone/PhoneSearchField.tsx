import type { FormEvent } from "react";
import { Search, X } from "lucide-react";

interface PhoneSearchFieldProps {
  value: string;
  placeholder: string;
  autoFocus?: boolean;
  onChange: (value: string) => void;
  onSubmit: () => void;
}

export function PhoneSearchField({
  value,
  placeholder,
  autoFocus = false,
  onChange,
  onSubmit,
}: PhoneSearchFieldProps) {
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit();
  };

  return (
    <form onSubmit={submit} className="relative">
      <Search className="pointer-events-none absolute top-1/2 left-3 h-[18px] w-[18px] -translate-y-1/2 text-neutral-400" />
      <input
        type="search"
        enterKeyHint="search"
        autoCapitalize="off"
        autoCorrect="off"
        autoFocus={autoFocus}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={placeholder}
        className="h-11 w-full appearance-none rounded-xl border border-neutral-200 bg-neutral-50 pr-11 pl-10 text-base text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-100 [&::-webkit-search-cancel-button]:hidden"
      />
      {value && (
        <button
          type="button"
          onClick={() => onChange("")}
          aria-label="Clear search"
          className="absolute inset-y-0 right-0 flex w-11 items-center justify-center text-neutral-400"
        >
          <X className="h-4 w-4" />
        </button>
      )}
    </form>
  );
}
