import { useCallback, useRef, useState, useSyncExternalStore, type PointerEvent } from "react";

const matches = (query: string) => window.matchMedia?.(query).matches ?? false;

/** No room for two columns; the same width as in the styles. */
export const isNarrow = () => matches("(max-width: 820px)");

/** The trip lies in a sheet over the map. A phone on its side is too low for that; the same as in trip.css. */
export const isPhone = () => matches("(max-width: 820px) and (min-height: 521px), (max-width: 599px)");

const listen = (changed: () => void) => {
  window.addEventListener("resize", changed);
  return () => window.removeEventListener("resize", changed);
};
export const usePhone = () => useSyncExternalStore(listen, isPhone, () => false);

/** The sheet covers the map, half of it, or only leaves the name of the trip at the bottom. */
export const FULL = 0;
export const HALF = 1;
export const AWAY = 2;
export type SheetStop = typeof FULL | typeof HALF | typeof AWAY;

// This and the 42% below are also in trip.css, which places the sheet when nobody is dragging it.
const PEEK = 84;
/** Pixels a millisecond: a flick goes to the next stop, however short it was. */
const FLICK = 0.5;

/** How far the sheet is pushed down at each of its three stops. */
const stops = () => [0, window.innerHeight * 0.42, window.innerHeight - PEEK];

/** The stop for a sheet that was let go at `y` while it moved at `speed`, downwards when positive. */
export function stopAfter(all: number[], y: number, speed: number): SheetStop {
  if (Math.abs(speed) >= FLICK) {
    const next = speed > 0 ? all.findIndex((stop) => stop > y) : all.findLastIndex((stop) => stop < y);
    return (next < 0 ? (speed > 0 ? AWAY : FULL) : next) as SheetStop;
  }
  const nearest = all.reduce((best, stop) => (Math.abs(stop - y) < Math.abs(best - y) ? stop : best));
  return all.indexOf(nearest) as SheetStop;
}

/** On a phone the list is a sheet over the map. Everywhere else none of this has any effect. */
export function useSheet() {
  const [stop, setStop] = useState<SheetStop>(HALF);
  const [dragged, setDragged] = useState<number | null>(null);
  const start = useRef<{ pointer: number; sheet: number; moved: boolean } | null>(null);
  const last = useRef({ y: 0, at: 0, speed: 0 });

  // Behind a full sheet nobody sees the map, so it stays as it was for half of it.
  const covered = useCallback(() => (isPhone() ? window.innerHeight - stops()[stop || HALF] : 0), [stop]);

  const end = (event: PointerEvent) => {
    if (dragged === null) return;
    // A finger that stopped before it let go did not flick.
    const speed = event.timeStamp - last.current.at < 80 ? last.current.speed : 0;
    setStop(stopAfter(stops(), dragged, speed));
    setDragged(null);
  };

  return {
    stop,
    setStop,
    /** Pixels of the map that the sheet covers. */
    covered,
    root: {
      "data-sheet": stop,
      "data-moving": dragged !== null || undefined,
      style: dragged === null ? undefined : ({ "--y": `${dragged}px` } as React.CSSProperties),
    },
    handle: {
      onPointerDown: (event: PointerEvent<HTMLButtonElement>) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        start.current = { pointer: event.clientY, sheet: stops()[stop], moved: false };
        last.current = { y: event.clientY, at: event.timeStamp, speed: 0 };
      },
      onPointerMove: (event: PointerEvent) => {
        const from = start.current;
        if (!from || !event.buttons) return;
        const by = event.clientY - from.pointer;
        if (Math.abs(by) > 5) from.moved = true;
        const { y, at } = last.current;
        if (event.timeStamp > at) last.current = { y: event.clientY, at: event.timeStamp, speed: (event.clientY - y) / (event.timeStamp - at) };
        if (from.moved) setDragged(Math.max(0, Math.min(stops()[AWAY], from.sheet + by)));
      },
      onPointerUp: end,
      onPointerCancel: end,
      // Half goes to full, full to away, away to half.
      onClick: () => {
        if (!start.current?.moved) setStop(((stop + 2) % 3) as SheetStop);
        start.current = null;
      },
    },
  };
}
