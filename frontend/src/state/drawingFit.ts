/** Excalidraw does not zoom out further than this. */
const MIN_ZOOM = 0.1;
/** Space kept free around the drawing, in pixels on the screen. */
const MARGIN = 12;

export interface DrawingView {
  scrollX: number;
  scrollY: number;
  zoom: number;
}

/**
 * How to show a whole drawing in a view of the given size. A drawing that is too large for that
 * starts at its top left corner. `bounds` are its left, top, right and bottom edges.
 */
export function fitDrawing(
  [left, top, right, bottom]: readonly [number, number, number, number],
  width: number,
  height: number
): DrawingView {
  const drawingWidth = Math.max(1, right - left);
  const drawingHeight = Math.max(1, bottom - top);
  const fitting = Math.min(
    (width - 2 * MARGIN) / drawingWidth,
    (height - 2 * MARGIN) / drawingHeight
  );
  const zoom = Math.min(1, Math.max(MIN_ZOOM, fitting));
  // Excalidraw shows a point at (point + scroll) * zoom
  const scroll = (start: number, size: number, viewSize: number) =>
    Math.max(MARGIN, (viewSize - size * zoom) / 2) / zoom - start;
  return {
    scrollX: scroll(left, drawingWidth, width),
    scrollY: scroll(top, drawingHeight, height),
    zoom,
  };
}
