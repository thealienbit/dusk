import { useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { LayoutGrid, PenTool, Plus } from "lucide-react";
import { api, type TreeNode } from "../../api";
import { diagramsHref, drawingName, drawingsIn } from "../../state/drawings";

interface DiagramsPanelProps {
  slug: string;
  tree: TreeNode[];
  activePath: string | null;
  /** Shows only drawings whose path contains it (the side panel's search box). */
  filter: string;
  onCreated: () => void;
}

/** Diagrams mode's side panel: the project's drawings, and a way to start a new one. */
export function DiagramsPanel({ slug, tree, activePath, filter, onCreated }: DiagramsPanelProps) {
  const navigate = useNavigate();
  const drawings = useMemo(() => {
    const query = filter.trim().toLowerCase();
    return drawingsIn(tree).filter((path) => !query || path.toLowerCase().includes(query));
  }, [tree, filter]);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  const create = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return;
    setError(null);
    try {
      const res = await api.createExcalidraw(slug, trimmed);
      onCreated();
      setCreating(false);
      setName("");
      navigate(diagramsHref(slug, res.path));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the drawing");
    }
  };

  const row =
    "flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs transition hover:bg-neutral-200/60 dark:hover:bg-neutral-800";
  return (
    <div className="min-h-0 flex-1 overflow-y-auto p-2" aria-label="Drawings">
      <div className="mb-1 flex items-center justify-between px-2 py-1">
        <span className="text-[11px] font-semibold tracking-wide text-neutral-500 uppercase">
          Drawings
        </span>
        <button
          type="button"
          onClick={() => setCreating((v) => !v)}
          title="New drawing"
          aria-label="New drawing"
          className="rounded p-0.5 text-neutral-500 hover:bg-neutral-200/60 hover:text-neutral-900 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
        >
          <Plus className="h-3.5 w-3.5" />
        </button>
      </div>
      {creating && (
        <form onSubmit={create} className="mb-2 px-2">
          <input
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") setCreating(false);
            }}
            placeholder="Drawing name"
            aria-label="New drawing name"
            className="h-7 w-full rounded-md border border-neutral-200 bg-white px-2 text-xs dark:border-neutral-800 dark:bg-neutral-900"
          />
          {error && <p className="mt-1 text-[11px] text-rose-600">{error}</p>}
        </form>
      )}
      <Link
        to={`${diagramsHref(slug)}?list`}
        className={`${row} text-neutral-600 dark:text-neutral-400`}
      >
        <LayoutGrid className="h-3.5 w-3.5 shrink-0" />
        All drawings
      </Link>
      {drawings.length === 0 && (
        <p className="px-2 py-2 text-xs text-neutral-400">
          {filter.trim() ? "No drawing matches." : "No drawings yet."}
        </p>
      )}
      {drawings.map((path) => (
        <Link
          key={path}
          to={diagramsHref(slug, path)}
          title={path}
          aria-current={path === activePath ? "true" : undefined}
          className={`${row} ${
            path === activePath
              ? "bg-neutral-200/80 font-medium text-neutral-950 dark:bg-neutral-800 dark:text-neutral-50"
              : "text-neutral-700 dark:text-neutral-300"
          }`}
        >
          <PenTool className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
          <span className="truncate">{drawingName(path)}</span>
        </Link>
      ))}
    </div>
  );
}
