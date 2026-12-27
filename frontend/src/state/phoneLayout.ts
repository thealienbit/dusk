import { useEffect, useRef, useState } from "react";

/** Windows narrower than this get the phone layout, such as an iPad app in Split View. */
const PHONE_MAX_WIDTH = 767;
/** A touch screen whose short side is under this is a phone, also when it is held sideways. */
const PHONE_SHORT_SIDE = 500;
/** Browser bars also shorten the visible area, but by less than this. */
const KEYBOARD_MIN_HEIGHT = 150;

export interface WindowShape {
  width: number;
  screenShortSide: number;
  touch: boolean;
}

export function isPhoneShape({ width, screenShortSide, touch }: WindowShape): boolean {
  return width <= PHONE_MAX_WIDTH || (touch && screenShortSide < PHONE_SHORT_SIDE);
}

function isPhoneWindow(): boolean {
  return isPhoneShape({
    width: window.innerWidth,
    screenShortSide: Math.min(window.screen.width, window.screen.height),
    touch: window.matchMedia("(pointer: coarse)").matches,
  });
}

/** Whether Dusk shows its phone layout. Follows the window as it is resized or turned. */
export function usePhoneLayout(): boolean {
  const [phone, setPhone] = useState(isPhoneWindow);
  useEffect(() => {
    const update = () => setPhone(isPhoneWindow());
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);
  return phone;
}

export interface VisibleArea {
  top: number;
  height: number;
  keyboardOpen: boolean;
}

/**
 * The part of the window the on-screen keyboard leaves free. Browsers lay the keyboard over the
 * page instead of shrinking it. Null while the layout does not need it.
 */
export function useVisibleArea(enabled: boolean): VisibleArea | null {
  const [area, setArea] = useState<VisibleArea | null>(null);
  useEffect(() => {
    const viewport = window.visualViewport;
    if (!enabled || !viewport) {
      setArea(null);
      return;
    }
    const update = () => {
      if (viewport.scale > 1.01) return; // zoomed in by the user, not made smaller by a keyboard
      const top = Math.round(viewport.offsetTop);
      const height = Math.round(viewport.height);
      const keyboardOpen =
        document.documentElement.clientHeight - viewport.height > KEYBOARD_MIN_HEIGHT;
      setArea((prev) =>
        prev && prev.top === top && prev.height === height && prev.keyboardOpen === keyboardOpen
          ? prev
          : { top, height, keyboardOpen }
      );
    };
    update();
    viewport.addEventListener("resize", update);
    viewport.addEventListener("scroll", update);
    return () => {
      viewport.removeEventListener("resize", update);
      viewport.removeEventListener("scroll", update);
    };
  }, [enabled]);
  return area;
}

/**
 * Makes a dialog fill the free part of a phone's screen. The browser places a dialog in the whole
 * window, so the on-screen keyboard would cover its buttons.
 */
export function usePhoneDialogArea(): { top: number; height: number } | undefined {
  const area = useVisibleArea(usePhoneLayout());
  return area ? { top: area.top, height: area.height } : undefined;
}

/**
 * Scrolls to a message on a phone, where the button that led to it can be a screen away. Goes on
 * the element that shows the message.
 */
export function useShowMessage<T extends HTMLElement>(message: string | null) {
  const ref = useRef<T | null>(null);
  const phone = usePhoneLayout();
  useEffect(() => {
    if (phone && message) ref.current?.scrollIntoView({ block: "nearest" });
  }, [phone, message]);
  return ref;
}
