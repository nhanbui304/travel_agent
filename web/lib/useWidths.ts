import { useState } from "react";

export type Side = "left" | "right";
export type Widths = Partial<Record<Side, number>>;

export const LIMITS: Record<Side, [least: number, most: number]> = { left: [320, 620], right: [250, 480] };
/** The same as in trip.css. */
const USUAL: Record<Side, [least: number, part: number, most: number]> = { left: [340, 0.3, 420], right: [270, 0.21, 340] };
const KEY = "trip-widths";

const within = (value: number, [least, most]: [number, number]) => Math.round(Math.max(least, Math.min(most, value)));
export const allowed = (side: Side, width: number) => within(width, LIMITS[side]);
export const usual = (side: Side) => within(window.innerWidth * USUAL[side][1], [USUAL[side][0], USUAL[side][2]]);

function read(): Widths {
  try {
    const kept = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Record<string, unknown> | null;
    return Object.fromEntries((["left", "right"] as const).flatMap((side) => (typeof kept?.[side] === "number" ? [[side, allowed(side, kept[side])]] : [])));
  } catch {
    return {};
  }
}

/** How wide somebody made the two panels, kept in this browser. Undefined is as wide as usual. */
export function useWidths(): [Widths, (side: Side, width: number | undefined) => void] {
  const [widths, setWidths] = useState(read);
  return [
    widths,
    (side, width) => {
      const next = { ...widths, [side]: width === undefined ? undefined : allowed(side, width) };
      setWidths(next);
      try {
        localStorage.setItem(KEY, JSON.stringify(next));
      } catch {
        // Then it is only for this visit.
      }
    },
  ];
}
