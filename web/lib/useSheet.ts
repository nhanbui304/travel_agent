import { useCallback, useRef, useState, type PointerEvent } from "react";

const matches = (query: string) => window.matchMedia?.(query).matches ?? false;

/** No room for two columns; the same width as in the styles. */
export const isNarrow = () => matches("(max-width: 820px)");

/** The trip lies in a sheet over the map. A phone on its side is too low for that; the same as in trip.css. */
export const isPhone = () => matches("(max-width: 820px) and (min-height: 521px), (max-width: 599px)");

// These two and the 42% below are also in trip.css, which places the sheet when nobody is dragging it.
const TOP = 64;
const LOW = 226;

/** How far the sheet is pushed down at each of its three stops: full, half, low. */
const stops = () => [0, window.innerHeight * 0.42, window.innerHeight - TOP - LOW];

/** On a phone the list is a sheet over the map. Everywhere else none of this has any effect. */
export function useSheet() {
  const [stop, setStop] = useState(1);
  const [dragged, setDragged] = useState<number | null>(null);
  const start = useRef<{ pointer: number; sheet: number; moved: boolean } | null>(null);

  const covered = useCallback(() => (isPhone() ? window.innerHeight - TOP - stops()[stop] : 0), [stop]);

  const end = () => {
    if (dragged !== null) {
      const all = stops();
      const nearest = all.reduce((best, y) => (Math.abs(y - dragged) < Math.abs(best - dragged) ? y : best));
      setStop(all.indexOf(nearest));
      setDragged(null);
    }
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
      },
      onPointerMove: (event: PointerEvent) => {
        const from = start.current;
        if (!from || !event.buttons) return;
        const by = event.clientY - from.pointer;
        if (Math.abs(by) > 5) from.moved = true;
        if (from.moved) setDragged(Math.max(0, Math.min(stops()[2], from.sheet + by)));
      },
      onPointerUp: end,
      onPointerCancel: end,
      // Half goes to full, full to low, low to half.
      onClick: () => {
        if (!start.current?.moved) setStop((stop + 2) % 3);
        start.current = null;
      },
    },
  };
}
