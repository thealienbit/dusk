import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Link } from "react-router-dom";
import { Info } from "lucide-react";
import type { PageData } from "../api";

const PANEL_WIDTH = 384;
const VIEWPORT_MARGIN = 8;
const OPEN_DELAY_MS = 80;
// Long enough to cross the gap between the icon and the panel.
const CLOSE_DELAY_MS = 180;

/** The page's frontmatter as text, without the empty fields. */
export function pageMetadata(page: PageData): [key: string, value: string][] {
  return Object.entries(page.frontmatter || {})
    .filter(([, v]) => v !== "" && v !== null && !(Array.isArray(v) && v.length === 0))
    .map(([key, v]) => [key, Array.isArray(v) ? v.join(", ") : String(v)]);
}

interface PageInfoProps {
  page: PageData;
  hrefFor: (path: string) => string;
}

/**
 * Info icon for the top bar. Hover or keyboard focus shows the page's metadata and links,
 * click keeps the panel open until Escape, an outside click or a second click.
 */
export function PageInfo({ page, hrefFor }: PageInfoProps) {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [position, setPosition] = useState({ top: 0, left: 0, width: PANEL_WIDTH });
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const timerRef = useRef<number | undefined>(undefined);

  const close = useCallback(() => {
    window.clearTimeout(timerRef.current);
    setOpen(false);
    setPinned(false);
  }, []);

  const scheduleOpen = (next: boolean) => {
    window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(
      () => setOpen(next),
      next ? OPEN_DELAY_MS : CLOSE_DELAY_MS
    );
  };

  useEffect(() => () => window.clearTimeout(timerRef.current), []);

  useLayoutEffect(() => {
    if (!open || !triggerRef.current) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const width = Math.min(PANEL_WIDTH, window.innerWidth - VIEWPORT_MARGIN * 2);
    setPosition({
      top: rect.bottom + 6,
      left: Math.max(
        VIEWPORT_MARGIN,
        Math.min(rect.left, window.innerWidth - width - VIEWPORT_MARGIN)
      ),
      width,
    });
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) close();
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      // Focusing the icon opens the panel, so close after moving focus.
      if (rootRef.current?.contains(document.activeElement)) triggerRef.current?.focus();
      close();
    };
    window.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("resize", close);
    return () => {
      window.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("resize", close);
    };
  }, [open, close]);

  const metadata = pageMetadata(page);
  const unresolved = page.unresolved_links.length;
  const label = unresolved > 0 ? `Page info, ${unresolved} unresolved links` : "Page info";

  return (
    <div
      ref={rootRef}
      className="flex shrink-0"
      onMouseEnter={() => scheduleOpen(true)}
      onMouseLeave={() => {
        if (pinned) window.clearTimeout(timerRef.current);
        else scheduleOpen(false);
      }}
      onBlur={(e) => {
        if (!pinned && !rootRef.current?.contains(e.relatedTarget)) scheduleOpen(false);
      }}
      onKeyDown={(e) => {
        // Activate the focused icon or link instead of the side panel's selected row.
        if (e.key === "Enter") e.stopPropagation();
      }}
    >
      <button
        ref={triggerRef}
        type="button"
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        onFocus={(e) => {
          if (e.currentTarget.matches(":focus-visible")) scheduleOpen(true);
        }}
        onClick={() => {
          if (pinned) {
            close();
            return;
          }
          window.clearTimeout(timerRef.current);
          setPinned(true);
          setOpen(true);
        }}
        className={`relative inline-flex h-6 w-6 items-center justify-center rounded transition ${
          open
            ? "bg-neutral-200/70 text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
            : "text-neutral-400 hover:bg-neutral-200/70 hover:text-neutral-800 dark:hover:bg-neutral-800 dark:hover:text-neutral-200"
        }`}
      >
        <Info className="h-3.5 w-3.5" />
        {unresolved > 0 && (
          <span className="absolute top-0.5 right-0.5 h-1.5 w-1.5 rounded-full bg-rose-500" />
        )}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Page info"
          style={position}
          className="fixed z-40 max-h-[70vh] space-y-4 overflow-y-auto rounded-lg border border-neutral-200 bg-white p-4 text-xs shadow-lg dark:border-neutral-800 dark:bg-neutral-900"
        >
          {metadata.length > 0 && (
            <Section title="Metadata">
              <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5">
                {metadata.map(([key, value]) => (
                  <div key={key} className="contents">
                    <dt className="text-neutral-500 dark:text-neutral-400">{key}</dt>
                    <dd className="font-mono text-[11px] leading-4 break-words text-neutral-800 dark:text-neutral-200">
                      {value}
                    </dd>
                  </div>
                ))}
              </dl>
            </Section>
          )}

          <Section title={`Outgoing Links (${page.links.length})`}>
            <PageLinks paths={page.links} hrefFor={hrefFor} onNavigate={close} />
          </Section>

          <Section title={`Backlinks (${page.backlinks.length})`}>
            <PageLinks paths={page.backlinks} hrefFor={hrefFor} onNavigate={close} />
          </Section>

          {unresolved > 0 && (
            <Section title={`Unresolved (${unresolved})`} tone="text-rose-500">
              <ul className="space-y-1 font-mono text-[11px] break-words text-rose-600 dark:text-rose-400">
                {page.unresolved_links.map((target, idx) => (
                  <li key={`${target}-${idx}`}>[[{target}]]</li>
                ))}
              </ul>
            </Section>
          )}
        </div>
      )}
    </div>
  );
}

function Section({
  title,
  tone = "text-neutral-400",
  children,
}: {
  title: string;
  tone?: string;
  children: ReactNode;
}) {
  return (
    <section>
      <h3 className={`mb-2 text-[11px] font-medium tracking-wider uppercase ${tone}`}>{title}</h3>
      {children}
    </section>
  );
}

function PageLinks({
  paths,
  hrefFor,
  onNavigate,
}: {
  paths: string[];
  hrefFor: (path: string) => string;
  onNavigate: () => void;
}) {
  if (paths.length === 0) return <p className="text-neutral-400">None</p>;
  return (
    <ul className="space-y-1">
      {paths.map((path) => (
        <li key={path}>
          <Link
            to={hrefFor(path)}
            onClick={onNavigate}
            className="block break-words text-neutral-700 hover:text-neutral-950 hover:underline dark:text-neutral-300 dark:hover:text-neutral-50"
          >
            {path}
          </Link>
        </li>
      ))}
    </ul>
  );
}
