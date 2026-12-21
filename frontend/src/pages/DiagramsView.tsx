import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowUpRight, Plus } from "lucide-react";
import { api } from "../api";
import { useProjectHistory } from "./ProjectLayout";

function pageHref(slug: string, path: string) {
  return `/projects/${encodeURIComponent(slug)}/page/${path
    .split("/")
    .map(encodeURIComponent)
    .join("/")}`;
}

export function DiagramsView() {
  const { slug = "" } = useParams();
  const navigate = useNavigate();
  const { refreshTree } = useProjectHistory();

  const [drawings, setDrawings] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState("");
  const [createError, setCreateError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .dashboard(slug)
      .then((res) => {
        if (active) setDrawings(res.drawings || []);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [slug]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = newName.trim();
    if (!trimmed) return;
    setSubmitting(true);
    setCreateError(null);
    try {
      const res = await api.createExcalidraw(slug, trimmed);
      refreshTree();
      navigate(pageHref(slug, res.path));
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "Could not create drawing");
    } finally {
      setSubmitting(false);
    }
  };

  if (error) {
    return (
      <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-300">
        {error}
      </div>
    );
  }

  if (drawings === null) {
    return <p className="text-sm text-neutral-400">Loading…</p>;
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-neutral-200 pb-5 dark:border-neutral-800">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-neutral-950 dark:text-neutral-50">
            Excalidraw Drawings
          </h1>
          <p className="mt-1 text-sm text-neutral-500">
            {drawings.length} {drawings.length === 1 ? "drawing" : "drawings"} in{" "}
            <code className="text-xs">Excalidraw/</code>
          </p>
        </div>

        {!creating && (
          <button
            type="button"
            onClick={() => {
              setCreating(true);
              setCreateError(null);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-950 dark:hover:bg-neutral-200"
          >
            <Plus className="h-3.5 w-3.5" />
            New Drawing
          </button>
        )}
      </header>

      {creating && (
        <form
          onSubmit={handleCreate}
          className="rounded-xl border border-neutral-200 bg-neutral-50/70 p-4 dark:border-neutral-800 dark:bg-neutral-900/50"
        >
          <label className="block text-xs font-medium text-neutral-700 dark:text-neutral-300">
            Drawing name
          </label>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <input
              type="text"
              autoFocus
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="e.g. auth-flow or service-map"
              className="min-w-[220px] flex-1 rounded-lg border border-neutral-200 bg-white px-3 py-1.5 text-sm text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
            />
            <button
              type="submit"
              disabled={submitting || !newName.trim()}
              className="rounded-lg bg-neutral-900 px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-neutral-800 disabled:opacity-40 dark:bg-neutral-100 dark:text-neutral-950 dark:hover:bg-neutral-200"
            >
              {submitting ? "Creating…" : "Create & Open"}
            </button>
            <button
              type="button"
              onClick={() => {
                setCreating(false);
                setNewName("");
                setCreateError(null);
              }}
              className="rounded-lg border border-neutral-200 px-3 py-1.5 text-xs font-medium text-neutral-600 hover:bg-neutral-100 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
            >
              Cancel
            </button>
          </div>
          {createError && (
            <p className="mt-2 text-xs text-rose-600 dark:text-rose-400">{createError}</p>
          )}
        </form>
      )}

      {drawings.length === 0 ? (
        <div className="rounded-xl border border-dashed border-neutral-300 px-6 py-12 text-center text-sm text-neutral-500 dark:border-neutral-800 dark:text-neutral-400">
          No drawings yet. Click <strong>New Drawing</strong> above to sketch one right here, or
          generate one from <code className="rounded bg-neutral-100 px-1.5 py-0.5 text-xs dark:bg-neutral-800">_meta/diagrams/</code>.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {drawings.map((path) => (
            <Link
              key={path}
              to={pageHref(slug, path)}
              className="group flex items-start justify-between rounded-xl border border-neutral-200 bg-white p-4 transition hover:border-neutral-400 dark:border-neutral-800 dark:bg-neutral-900/60 dark:hover:border-neutral-600"
            >
              <div className="min-w-0">
                <div className="truncate text-sm font-medium text-neutral-950 dark:text-neutral-50">
                  {path.split("/").slice(-1)[0].replace(/\.excalidraw\.md$/, "")}
                </div>
                <div className="mt-0.5 truncate font-mono text-xs text-neutral-400">{path}</div>
              </div>
              <ArrowUpRight className="h-4 w-4 shrink-0 text-neutral-300 transition group-hover:text-neutral-700 dark:text-neutral-600 dark:group-hover:text-neutral-200" />
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
