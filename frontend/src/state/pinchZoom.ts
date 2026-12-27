/** Distance between two fingers, and the point halfway. */
function measure(touches: TouchList): { distance: number; x: number; y: number } {
  const [a, b] = [touches[0], touches[1]];
  return {
    distance: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY),
    x: (a.clientX + b.clientX) / 2,
    y: (a.clientY + b.clientY) / 2,
  };
}

/**
 * Calls `onPinch` as two fingers move apart or together, with how much they did since the last
 * call and the point between them. One finger keeps scrolling the element. Returns a clean-up.
 */
export function attachPinchZoom(
  element: HTMLElement,
  onPinch: (factor: number, point: { x: number; y: number }) => void
): () => void {
  let last = 0;
  const onStart = (e: TouchEvent) => {
    last = e.touches.length === 2 ? measure(e.touches).distance : 0;
  };
  const onMove = (e: TouchEvent) => {
    if (e.touches.length !== 2) return;
    e.preventDefault(); // or the browser zooms the whole page
    const { distance, x, y } = measure(e.touches);
    if (last > 0 && distance > 0) onPinch(distance / last, { x, y });
    last = distance;
  };
  element.addEventListener("touchstart", onStart, { passive: true });
  element.addEventListener("touchmove", onMove, { passive: false });
  element.addEventListener("touchend", onStart, { passive: true });
  return () => {
    element.removeEventListener("touchstart", onStart);
    element.removeEventListener("touchmove", onMove);
    element.removeEventListener("touchend", onStart);
  };
}
