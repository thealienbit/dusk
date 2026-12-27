import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Minus, Plus, Scan, X } from "lucide-react";
import { attachPinchZoom } from "../state/pinchZoom";

interface DiagramModalProps {
  svgHtml: string;
  onClose: () => void;
}

function parseSvgDimensions(svgHtml: string): { w: number; h: number } {
  const parser = new DOMParser();
  const doc = parser.parseFromString(svgHtml, "image/svg+xml");
  const svg = doc.querySelector("svg");
  if (!svg) return { w: 800, h: 500 };

  const vb = svg.getAttribute("viewBox");
  if (vb) {
    const parts = vb.trim().split(/[\s,]+/).map(Number);
    if (parts.length === 4 && parts[2] > 0 && parts[3] > 0) {
      return { w: parts[2], h: parts[3] };
    }
  }
  const w = parseFloat(svg.getAttribute("width") || "800") || 800;
  const h = parseFloat(svg.getAttribute("height") || "500") || 500;
  return { w, h };
}

export function DiagramModal({ svgHtml, onClose }: DiagramModalProps) {
  const stageRef = useRef<HTMLDivElement>(null);
  const svgWrapRef = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState<number>(1);
  const [panning, setPanning] = useState(false);
  const dragOrigin = useRef<{ x: number; y: number; scrollLeft: number; scrollTop: number } | null>(
    null
  );

  const natural = useRef(parseSvgDimensions(svgHtml));

  const computeFitZoom = useCallback(() => {
    const el = stageRef.current;
    if (!el) return 1;
    const margin = el.clientWidth < 768 ? 32 : 80;
    const availW = Math.max(300, el.clientWidth - margin);
    const availH = Math.max(240, el.clientHeight - margin);
    const { w, h } = natural.current;
    const fit = Math.min(availW / w, availH / h, 2.2);
    return Math.max(0.25, Number(fit.toFixed(3)));
  }, []);

  useLayoutEffect(() => {
    if (svgWrapRef.current) svgWrapRef.current.innerHTML = svgHtml;
  }, [svgHtml]);

  // The point under the fingers, as a fraction of the diagram, which has to stay under them
  const pinchRef = useRef<{ x: number; y: number; atX: number; atY: number } | null>(null);

  // Normalize the SVG's width/height so zoom scales crisply
  useLayoutEffect(() => {
    const svg = svgWrapRef.current?.querySelector("svg");
    if (!svg) return;
    svg.style.maxWidth = "none";
    svg.style.width = `${Math.round(natural.current.w * zoom)}px`;
    svg.style.height = `${Math.round(natural.current.h * zoom)}px`;
    svg.style.display = "block";

    const stage = stageRef.current;
    const pinch = pinchRef.current;
    pinchRef.current = null;
    if (!stage || !pinch) return;
    const box = svg.getBoundingClientRect();
    stage.scrollLeft += box.left + pinch.atX * box.width - pinch.x;
    stage.scrollTop += box.top + pinch.atY * box.height - pinch.y;
  }, [svgHtml, zoom]);

  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    return attachPinchZoom(stage, (factor, { x, y }) => {
      const box = svgWrapRef.current?.getBoundingClientRect();
      if (!box?.width || !box.height) return;
      pinchRef.current = {
        x,
        y,
        atX: (x - box.left) / box.width,
        atY: (y - box.top) / box.height,
      };
      setZoom((z) => Math.min(4, Math.max(0.2, z * factor)));
    });
  }, []);

  useEffect(() => {
    natural.current = parseSvgDimensions(svgHtml);
    const id = requestAnimationFrame(() => setZoom(computeFitZoom()));
    return () => cancelAnimationFrame(id);
  }, [svgHtml, computeFitZoom]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (document.activeElement?.closest(".xterm")) return;
      if (e.key === "Escape") onClose();
      else if (e.key === "+" || e.key === "=") {
        setZoom((z) => Math.min(4, Number((z * 1.2).toFixed(3))));
      } else if (e.key === "-") {
        setZoom((z) => Math.max(0.2, Number((z / 1.2).toFixed(3))));
      } else if (e.key === "0") {
        setZoom(computeFitZoom());
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, computeFitZoom]);

  const handleWheel = (e: React.WheelEvent<HTMLDivElement>) => {
    if (!(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
    setZoom((z) => Math.min(4, Math.max(0.2, Number((z * factor).toFixed(3)))));
  };

  const handleMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.button !== 0 || !stageRef.current) return;
    setPanning(true);
    dragOrigin.current = {
      x: e.clientX,
      y: e.clientY,
      scrollLeft: stageRef.current.scrollLeft,
      scrollTop: stageRef.current.scrollTop,
    };
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!panning || !dragOrigin.current || !stageRef.current) return;
    stageRef.current.scrollLeft = dragOrigin.current.scrollLeft - (e.clientX - dragOrigin.current.x);
    stageRef.current.scrollTop = dragOrigin.current.scrollTop - (e.clientY - dragOrigin.current.y);
  };

  const stopPanning = () => {
    setPanning(false);
    dragOrigin.current = null;
  };

  return (
    <div
      className="fixed inset-0 z-50 flex flex-col bg-white/95 backdrop-blur-xs dark:bg-neutral-950/95"
      role="dialog"
      aria-modal="true"
      aria-label="Diagram viewer"
    >
      <div className="flex shrink-0 items-center justify-between border-b border-neutral-200 px-4 py-2.5 phone:px-3 phone:py-1.5 dark:border-neutral-800">
        <span className="text-xs text-neutral-500 phone:hidden">
          Drag to pan · Cmd/Ctrl + scroll or +/- to zoom · Esc to close
        </span>
        <div className="flex items-center gap-1.5 phone:flex-1 phone:justify-between">
          <div className="inline-flex items-center gap-0.5 rounded-lg border border-neutral-200 bg-white p-0.5 dark:border-neutral-800 dark:bg-neutral-900">
            <button
              type="button"
              onClick={() => setZoom((z) => Math.max(0.2, Number((z / 1.2).toFixed(3))))}
              title="Zoom out (-)"
              aria-label="Zoom out"
              className="rounded p-1.5 text-neutral-600 hover:bg-neutral-100 phone:p-3.5 dark:text-neutral-300 dark:hover:bg-neutral-800"
            >
              <Minus className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setZoom(1)}
              title="Reset to 100%"
              className="min-w-12 rounded px-1.5 py-1 phone:h-11 text-center font-mono text-xs text-neutral-600 hover:bg-neutral-100 dark:text-neutral-300 dark:hover:bg-neutral-800"
            >
              {Math.round(zoom * 100)}%
            </button>
            <button
              type="button"
              onClick={() => setZoom((z) => Math.min(4, Number((z * 1.2).toFixed(3))))}
              title="Zoom in (+)"
              aria-label="Zoom in"
              className="rounded p-1.5 text-neutral-600 hover:bg-neutral-100 phone:p-3.5 dark:text-neutral-300 dark:hover:bg-neutral-800"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setZoom(computeFitZoom())}
              title="Fit to screen (0)"
              aria-label="Fit to screen"
              className="rounded p-1.5 text-neutral-600 hover:bg-neutral-100 phone:p-3.5 dark:text-neutral-300 dark:hover:bg-neutral-800"
            >
              <Scan className="h-3.5 w-3.5" />
            </button>
          </div>
          <button
            type="button"
            onClick={onClose}
            title="Close (Esc)"
            aria-label="Close diagram viewer"
            className="inline-flex items-center justify-center rounded-lg border border-neutral-200 bg-white p-2 text-neutral-600 transition hover:bg-neutral-100 hover:text-neutral-950 phone:h-11 phone:w-11 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:bg-neutral-800 dark:hover:text-neutral-50"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <div
        ref={stageRef}
        onWheel={handleWheel}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={stopPanning}
        onMouseLeave={stopPanning}
        className={`flex-1 touch-pan-x touch-pan-y overflow-auto select-none ${panning ? "cursor-grabbing" : "cursor-grab"}`}
      >
        <div className="inline-flex min-h-full min-w-full items-center justify-center p-10 phone:p-4">
          <div ref={svgWrapRef} className="shrink-0" />
        </div>
      </div>
    </div>
  );
}
