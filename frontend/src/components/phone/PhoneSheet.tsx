import { useEffect, useRef, type ReactNode } from "react";

interface PhoneSheetProps {
  label: string;
  onClose: () => void;
  children: ReactNode;
}

/** Choices that slide over the bottom of a phone screen. Tapping outside closes them. */
export function PhoneSheet({ label, onClose, children }: PhoneSheetProps) {
  const sheetRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    // A field inside may already have the focus
    if (!sheetRef.current?.contains(document.activeElement)) sheetRef.current?.focus();
  }, []);

  return (
    <div
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      className="absolute inset-0 z-40 flex flex-col justify-end bg-black/40"
    >
      <div
        ref={sheetRef}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        tabIndex={-1}
        onKeyDown={(e) => {
          if (e.key !== "Escape") return;
          e.preventDefault();
          onClose();
        }}
        className="max-h-[80%] overflow-y-auto rounded-t-2xl bg-neutral-50 pb-3 focus:outline-none dark:bg-neutral-950"
      >
        <div className="mx-auto mt-2 mb-3 h-1 w-9 rounded-full bg-neutral-300 dark:bg-neutral-700" />
        {children}
      </div>
    </div>
  );
}
