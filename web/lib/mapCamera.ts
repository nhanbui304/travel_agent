import { dayColor, type DaySelection, type Trip } from "./trip";

export type Pin = {
  key: string;
  day: number;
  order: number;
  lat: number;
  lon: number;
  title: string;
  color: string;
};

type Bounds = [[west: number, south: number], [east: number, north: number]];
type Camera = { center?: unknown; zoom?: number };

/** The part of a MapLibre map the camera moves need. */
export type MapLike = {
  easeTo(options: object): unknown;
  flyTo(options: object): unknown;
  jumpTo(options: object): unknown;
  resize(): unknown;
  stop(): unknown;
  cameraForBounds(bounds: Bounds, options: object): Camera | undefined;
};

const PADDING = { top: 72, bottom: 44, left: 44, right: 44 };
const PULL_OUT_MS = 650;
const DIVE_AT_MS = 800;
const DIVE_MS = 900;
const LEVEL_MS = 400;

const easeInOutCubic = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);

export function pinsForDay(trip: Trip, selected: DaySelection): Pin[] {
  return trip.days.flatMap((day, dayIndex) => {
    if (selected !== "all" && day.day_number !== selected) return [];
    return day.activities.flatMap((activity, index) =>
      typeof activity.lat === "number" && typeof activity.lon === "number"
        ? [
            {
              key: activity.id,
              day: day.day_number,
              order: index + 1,
              lat: activity.lat,
              lon: activity.lon,
              title: activity.title,
              color: dayColor(dayIndex),
            },
          ]
        : [],
    );
  });
}

function cameraFor(map: MapLike, pins: Pin[], maxZoom: number) {
  if (pins.length === 1) return { center: [pins[0].lon, pins[0].lat], zoom: maxZoom };
  const lons = pins.map((pin) => pin.lon);
  const lats = pins.map((pin) => pin.lat);
  const camera = map.cameraForBounds(
    [
      [Math.min(...lons), Math.min(...lats)],
      [Math.max(...lons), Math.max(...lats)],
    ],
    { padding: PADDING, maxZoom },
  );
  return { center: camera?.center ?? [pins[0].lon, pins[0].lat], zoom: camera?.zoom ?? 12 };
}

/** Show the pins at once, without moving through the map. */
export function showPins(map: MapLike, pins: Pin[]): void {
  if (pins.length) map.jumpTo({ ...cameraFor(map, pins, 15), pitch: 0 });
}

/**
 * Pull out until both days fit, swap the pins, then dive into the new day.
 * Returns a function that stops the move where it is.
 */
export function runDayTransition(
  map: MapLike,
  from: Pin[],
  to: Pin[],
  { reducedMotion, onReveal }: { reducedMotion: boolean; onReveal: () => void },
): () => void {
  if (!to.length) {
    onReveal();
    return () => {};
  }
  // A canvas that no longer fits its box shows blank tiles while moving.
  map.resize();
  if (reducedMotion) {
    onReveal();
    showPins(map, to);
    return () => {};
  }

  const wide = cameraFor(map, [...from, ...to], 14);
  map.easeTo({
    center: wide.center,
    zoom: Math.max(1, wide.zoom - 0.35),
    pitch: 0,
    duration: PULL_OUT_MS,
    easing: easeInOutCubic,
    essential: true,
  });
  const timers = [
    setTimeout(onReveal, PULL_OUT_MS),
    setTimeout(
      () => map.flyTo({ ...cameraFor(map, to, 15), pitch: 38, duration: DIVE_MS, essential: true }),
      DIVE_AT_MS,
    ),
    setTimeout(
      () => map.easeTo({ pitch: 0, duration: LEVEL_MS, essential: true }),
      DIVE_AT_MS + DIVE_MS,
    ),
  ];
  return () => {
    timers.forEach(clearTimeout);
    map.stop();
  };
}
