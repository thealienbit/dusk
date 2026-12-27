import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { SearchData } from "../../api";
import { splitPath } from "../../state/paths";
import { splitMatches } from "../../state/searchWords";
import { PhoneSearchField } from "./PhoneSearchField";
import { phoneHint } from "./styles";

/** Lines shown for each page. */
const MAX_LINES = 2;

interface PhoneSearchProps {
  query: string;
  data: SearchData | null;
  error: string | null;
  hrefFor: (path: string) => string;
}

/** Docs search on a phone: the search box, and a card for each page. */
export function PhoneSearch({ query, data, error, hrefFor }: PhoneSearchProps) {
  const navigate = useNavigate();
  const [text, setText] = useState(query);

  return (
    <div className="space-y-3">
      <PhoneSearchField
        value={text}
        placeholder="Search docs…"
        onChange={setText}
        onSubmit={() => {
          const next = text.trim();
          if (next) navigate(`?q=${encodeURIComponent(next)}`, { replace: true });
        }}
      />
      {error ? (
        <p role="alert" className="text-sm text-rose-700 dark:text-rose-300">
          {error}
        </p>
      ) : !data ? (
        <p className="text-sm text-neutral-500">Searching…</p>
      ) : (
        <p className="text-[13px] font-medium text-neutral-500 dark:text-neutral-400">
          {data.total === 0
            ? `No page matches “${query}”`
            : `${data.total} ${data.total === 1 ? "page" : "pages"}${
                data.hits.length < data.total ? `, showing ${data.hits.length}` : ""
              }`}
        </p>
      )}
      {data?.hits.map((hit) => {
        const { name, folder } = splitPath(hit.path.replace(/(\.excalidraw)?\.md$/, ""));
        return (
          <Link
            key={hit.path}
            to={hrefFor(hit.path)}
            className="block rounded-xl border border-neutral-200 bg-white px-3.5 py-3 active:bg-neutral-100 dark:border-neutral-800 dark:bg-neutral-900 dark:active:bg-neutral-800"
          >
            <span className="block truncate text-base font-medium">{name}</span>
            {folder && <span className={`block ${phoneHint}`}>{folder}</span>}
            {hit.lines.slice(0, MAX_LINES).map((line) => (
              <span
                key={line.line}
                className="mt-1.5 line-clamp-2 text-sm leading-5 [overflow-wrap:anywhere] text-neutral-600 dark:text-neutral-400"
              >
                {splitMatches(line.snippet, query).map((part, index) =>
                  part.match ? (
                    <mark
                      key={index}
                      className="rounded-xs bg-amber-200 text-neutral-950 dark:bg-amber-400/30 dark:text-neutral-50"
                    >
                      {part.text}
                    </mark>
                  ) : (
                    part.text
                  )
                )}
              </span>
            ))}
          </Link>
        );
      })}
    </div>
  );
}
