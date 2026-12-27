import type { Terminal } from "@xterm/xterm";

/** A finger that moves less than this taps instead of scrolling. */
const TAP_SLOP = 8;
/** How much of its speed a released scroll keeps after each millisecond. */
const GLIDE = 0.997;
/** Pixels per millisecond under which a released scroll stops. */
const MIN_SPEED = 0.05;
/** Programs that read the mouse move about this many lines for one turn of the wheel. */
const LINES_PER_WHEEL_TURN = 3;

/** Split a distance into whole steps, and what is left for the next movement. */
export function takeSteps(distance: number, step: number): { steps: number; rest: number } {
  const steps = Math.trunc(distance / step);
  return { steps, rest: distance - steps * step };
}

/**
 * Scrolls a terminal by touch, which xterm does not do itself. Programs that scroll their own
 * content get mouse wheel events instead. Returns a function that removes it.
 */
export function attachTouchScroll(container: HTMLElement, term: Terminal): () => void {
  let startY = 0;
  let lastY = 0;
  let lastTime = 0;
  let speed = 0;
  let rest = 0;
  let scrolling = false;
  let frame = 0;

  const scrollBy = (pixels: number, x: number, y: number) => {
    const screen = term.element?.querySelector(".xterm-screen");
    if (!screen?.clientHeight) return;
    const lineHeight = screen.clientHeight / term.rows;
    const readsWheel = !["none", "x10"].includes(term.modes.mouseTrackingMode);
    const ownScroll = readsWheel || term.buffer.active.type === "alternate";
    const taken = takeSteps(
      rest + pixels,
      readsWheel ? lineHeight * LINES_PER_WHEEL_TURN : lineHeight
    );
    rest = taken.rest;
    if (!ownScroll) {
      term.scrollLines(taken.steps);
      return;
    }
    for (let i = 0; i < Math.abs(taken.steps); i += 1) {
      screen.dispatchEvent(
        new WheelEvent("wheel", {
          deltaY: Math.sign(taken.steps),
          deltaMode: WheelEvent.DOM_DELTA_LINE,
          clientX: x,
          clientY: y,
          bubbles: true,
          cancelable: true,
        })
      );
    }
  };

  const onStart = (e: TouchEvent) => {
    cancelAnimationFrame(frame);
    scrolling = false;
    speed = 0;
    rest = 0;
    startY = lastY = e.touches[0].clientY;
    lastTime = e.timeStamp;
  };

  const onMove = (e: TouchEvent) => {
    if (e.touches.length !== 1) return;
    const { clientX, clientY } = e.touches[0];
    if (!scrolling && Math.abs(clientY - startY) < TAP_SLOP) return;
    scrolling = true;
    e.preventDefault(); // otherwise the browser also reports a click
    const moved = lastY - clientY;
    speed = moved / Math.max(1, e.timeStamp - lastTime);
    lastY = clientY;
    lastTime = e.timeStamp;
    scrollBy(moved, clientX, clientY);
  };

  const onEnd = (e: TouchEvent) => {
    if (!scrolling || e.touches.length > 0) return;
    scrolling = false;
    if (e.timeStamp - lastTime > 50) return; // the finger rested before it was lifted
    const { clientX, clientY } = e.changedTouches[0];
    let previous = performance.now();
    const glide = (now: number) => {
      const elapsed = Math.max(0, now - previous);
      previous = now;
      speed *= GLIDE ** elapsed;
      if (Math.abs(speed) < MIN_SPEED) return;
      scrollBy(speed * elapsed, clientX, clientY);
      frame = requestAnimationFrame(glide);
    };
    frame = requestAnimationFrame(glide);
  };

  container.addEventListener("touchstart", onStart, { passive: true });
  container.addEventListener("touchmove", onMove, { passive: false });
  container.addEventListener("touchend", onEnd);
  return () => {
    cancelAnimationFrame(frame);
    container.removeEventListener("touchstart", onStart);
    container.removeEventListener("touchmove", onMove);
    container.removeEventListener("touchend", onEnd);
  };
}
