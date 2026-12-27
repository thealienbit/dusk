import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { phoneCard } from "./styles";

export interface PhoneRecord {
  key: string;
  title: string;
  /** Where a tap goes, if the row is about a page. */
  to?: string;
  badge?: ReactNode;
  detail?: ReactNode;
}

/** The rows of a desktop table as cards, so nothing scrolls sideways. */
export function PhoneRecords({ records }: { records: PhoneRecord[] }) {
  return (
    <ul className="space-y-2">
      {records.map(({ key, title, to, badge, detail }) => {
        const content = (
          <>
            <span className="flex items-start justify-between gap-3">
              <span className="min-w-0 text-[15px] leading-5 font-medium [overflow-wrap:anywhere] text-neutral-950 dark:text-neutral-50">
                {title}
              </span>
              {badge && <span className="shrink-0">{badge}</span>}
            </span>
            {detail && (
              <span className="mt-1 block text-[13px] leading-[18px] [overflow-wrap:anywhere] text-neutral-500 dark:text-neutral-400">
                {detail}
              </span>
            )}
          </>
        );
        return (
          <li key={key}>
            {to ? (
              <Link to={to} className={`${phoneCard} active:bg-neutral-100 dark:active:bg-neutral-800`}>
                {content}
              </Link>
            ) : (
              <div className={phoneCard}>{content}</div>
            )}
          </li>
        );
      })}
    </ul>
  );
}
