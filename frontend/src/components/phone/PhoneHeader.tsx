import type { ReactNode } from "react";
import { ChevronLeft } from "lucide-react";
import { phoneHeaderBar, phoneHint, phoneIconButton } from "./styles";

interface PhoneHeaderProps {
  title: string;
  subtitle?: string;
  onBack?: () => void;
  /** Buttons at the right end. */
  children?: ReactNode;
}

/** The bar at the top of every phone screen. */
export function PhoneHeader({ title, subtitle, onBack, children }: PhoneHeaderProps) {
  return (
    <header className={`${phoneHeaderBar} gap-1 pr-2 ${onBack ? "pl-1" : "pl-4"}`}>
      {onBack && (
        <button type="button" onClick={onBack} aria-label="Back" className={phoneIconButton}>
          <ChevronLeft className="h-6 w-6" />
        </button>
      )}
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-[17px] leading-6 font-semibold">{title}</h1>
        {subtitle && <p className={phoneHint}>{subtitle}</p>}
      </div>
      {children}
    </header>
  );
}
