import { useState } from "react";
import { ChevronRight, FileText, Info } from "lucide-react";
import { Link } from "react-router-dom";
import type { PageData } from "../../api";
import { splitPath } from "../../state/paths";
import { pageMetadata } from "../PageInfo";
import { PhoneSheet } from "./PhoneSheet";
import { phoneGroup, phoneHint, phoneIconButton, phoneLabel, phoneRow, phoneRowIcon } from "./styles";

interface PhonePageInfoProps {
  page: PageData;
  hrefFor: (path: string) => string;
}

/** A docs page's metadata and links, which the desktop shows in a panel on hover. */
export function PhonePageInfo({ page, hrefFor }: PhonePageInfoProps) {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  const metadata = pageMetadata(page);
  const unresolved = page.unresolved_links;

  const links = (title: string, paths: string[]) =>
    paths.length > 0 && (
      <>
        <h2 className={phoneLabel}>{title}</h2>
        <div className={phoneGroup}>
          {paths.map((path) => {
            const { name, folder } = splitPath(path.replace(/\.md$/, ""));
            return (
              <Link key={path} to={hrefFor(path)} onClick={close} className={phoneRow}>
                <FileText className={phoneRowIcon} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate">{name}</span>
                  {folder && <span className={`block ${phoneHint}`}>{folder}</span>}
                </span>
                <ChevronRight className="h-4 w-4 shrink-0 text-neutral-400" />
              </Link>
            );
          })}
        </div>
      </>
    );

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={
          unresolved.length > 0 ? `Page info, ${unresolved.length} unresolved links` : "Page info"
        }
        aria-haspopup="dialog"
        className={`relative ${phoneIconButton}`}
      >
        <Info className="h-5 w-5" />
        {unresolved.length > 0 && (
          <span className="absolute top-2 right-2 h-2 w-2 rounded-full bg-rose-500" />
        )}
      </button>

      {open && (
        <PhoneSheet label="Page info" onClose={close}>
          <h2 className="px-4 pb-2 text-[17px] font-semibold">Page info</h2>
          {metadata.length > 0 && (
            <dl className={phoneGroup}>
              {metadata.map(([key, value]) => (
                <div key={key} className="flex min-h-11 items-center justify-between gap-4 px-3.5 py-2">
                  <dt className="shrink-0 text-[15px] text-neutral-500 dark:text-neutral-400">
                    {key}
                  </dt>
                  <dd className="min-w-0 text-right font-mono text-[13px] [overflow-wrap:anywhere]">
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
          )}
          {links("Links from this page", page.links)}
          {links("Pages that link here", page.backlinks)}
          {unresolved.length > 0 && (
            <>
              <h2 className={phoneLabel}>Links to missing pages</h2>
              <ul className={`${phoneGroup} font-mono text-[13px] text-rose-600 dark:text-rose-400`}>
                {unresolved.map((target, index) => (
                  <li key={`${target}-${index}`} className="px-3.5 py-3 [overflow-wrap:anywhere]">
                    [[{target}]]
                  </li>
                ))}
              </ul>
            </>
          )}
        </PhoneSheet>
      )}
    </>
  );
}
