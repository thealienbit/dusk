import type { ReactNode } from "react";
import { useVisibleArea } from "../../state/phoneLayout";

/** The frame of a phone page outside a project. It ends where the on-screen keyboard starts. */
export function PhonePage({ children }: { children: ReactNode }) {
  const area = useVisibleArea(true);
  return (
    <div
      data-phone
      style={area ? { top: area.top, height: area.height } : undefined}
      className="fixed inset-x-0 top-0 flex h-dvh flex-col overflow-hidden bg-neutral-50 text-neutral-900 dark:bg-neutral-950 dark:text-neutral-100"
    >
      {children}
    </div>
  );
}
