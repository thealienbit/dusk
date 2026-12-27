import type { ReactNode } from "react";

interface PhoneSegmentsProps<T extends string> {
  label: string;
  options: { id: T; label: ReactNode }[];
  value: T;
  onChange: (value: T) => void;
}

/** Two or three views of the same thing, side by side. */
export function PhoneSegments<T extends string>({
  label,
  options,
  value,
  onChange,
}: PhoneSegmentsProps<T>) {
  return (
    <div
      role="group"
      aria-label={label}
      className="flex min-w-0 flex-1 rounded-xl bg-neutral-200/70 p-0.5 dark:bg-neutral-900"
    >
      {options.map((option) => (
        <button
          key={option.id}
          type="button"
          onClick={() => onChange(option.id)}
          aria-pressed={value === option.id}
          className={`flex h-10 min-w-0 flex-1 items-center justify-center gap-1.5 rounded-[10px] text-[15px] font-medium ${
            value === option.id
              ? "bg-white text-neutral-950 shadow-xs dark:bg-neutral-800 dark:text-neutral-50"
              : "text-neutral-500 dark:text-neutral-400"
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
