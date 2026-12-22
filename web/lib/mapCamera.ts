import { dayColor, photoUrl, placeName, type DaySelection, type Trip } from "./trip";

export type Pin = {
  key: string;
  day: number;
  order: number;
  lat: number;
  lon: number;
  title: string;
  color: string;
  meal?: boolean;
  photo?: string;
};

/** What the map's own parts are called for screen readers and in tooltips. */
export const MAP_WORDS = {
  "Map.Title": "Bản đồ",
  "AttributionControl.ToggleAttribution": "Nguồn bản đồ",
  "NavigationControl.ZoomIn": "Phóng to",
  "NavigationControl.ZoomOut": "Thu nhỏ",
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

/** Pixels at the edges of the map that pins should stay out of. */
export type Padding = { top: number; bottom: number; left: number; right: number };

const PADDING: Padding = { top: 72, bottom: 44, left: 44, right: 44 };
export const PULL_OUT_MS = 600;
const DIVE_AT_MS = 680;
const DIVE_MS = 950;
const LEVEL_MS = 450;
export const FLIGHT_MS = DIVE_AT_MS + DIVE_MS;

export type View = { center: [lon: number, lat: number]; zoom: number };

const KEPT_MS = 15_000;
let left: (View & { at: number }) | null = null;

/** Remembers what a map showed when its page was left, so the next page's map can carry on from there. */
export function keepView(view: View): void {
  left = { ...view, at: Date.now() };
}

/** What the last page's map showed, once, and only just after leaving it. */
export function takeView(): View | null {
  const view = left;
  left = null;
  return view && Date.now() - view.at < KEPT_MS ? { center: view.center, zoom: view.zoom } : null;
}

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
              title: placeName(activity),
              color: dayColor(dayIndex),
              meal: activity.is_meal,
              photo: photoUrl(activity.thumbnail, 336, 192),
            },
          ]
        : [],
    );
  });
}

function cameraFor(map: MapLike, pins: Pin[], padding: Padding, maxZoom = 15) {
  if (pins.length === 1) return { center: [pins[0].lon, pins[0].lat], zoom: maxZoom };
  const lons = pins.map((pin) => pin.lon);
  const lats = pins.map((pin) => pin.lat);
  const camera = map.cameraForBounds(
    [
      [Math.min(...lons), Math.min(...lats)],
      [Math.max(...lons), Math.max(...lats)],
    ],
    { padding, maxZoom },
  );
  return { center: camera?.center ?? [pins[0].lon, pins[0].lat], zoom: camera?.zoom ?? 12 };
}

/** Show the pins at once, without moving through the map. */
export function showPins(map: MapLike, pins: Pin[], padding = PADDING): void {
  if (pins.length) map.jumpTo({ ...cameraFor(map, pins, padding), pitch: 0 });
}

export const DESCENT_MS = 2800;
const LANDING_MS = 700;

/** Come down from the whole country to the pins. Returns a function that stops the move where it is. */
export function descend(
  map: MapLike,
  pins: Pin[],
  { onReveal, padding = PADDING }: { onReveal: () => void; padding?: Padding },
): () => void {
  map.resize();
  map.flyTo({ ...cameraFor(map, pins, padding), pitch: 46, duration: DESCENT_MS, curve: 1.5, essential: true });
  const timers = [
    // The pins come up while the camera slows down.
    setTimeout(onReveal, DESCENT_MS - 500),
    setTimeout(() => map.easeTo({ pitch: 0, duration: LANDING_MS, essential: true }), DESCENT_MS),
  ];
  return () => {
    timers.forEach(clearTimeout);
    map.stop();
  };
}

/**
 * Pull out until both days fit, swap the pins, then dive into the new day.
 * Returns a function that stops the move where it is.
 */
export function runDayTransition(
  map: MapLike,
  from: Pin[],
  to: Pin[],
  { reducedMotion, onReveal, padding = PADDING }: { reducedMotion: boolean; onReveal: () => void; padding?: Padding },
): () => void {
  if (!to.length) {
    onReveal();
    return () => {};
  }
  // A canvas that no longer fits its box shows blank tiles while moving.
  map.resize();
  if (reducedMotion) {
    onReveal();
    showPins(map, to, padding);
    return () => {};
  }

  const wide = cameraFor(map, [...from, ...to], padding, 14);
  map.easeTo({
    center: wide.center,
    zoom: Math.max(1, wide.zoom - 0.6),
    pitch: 0,
    duration: PULL_OUT_MS,
    easing: easeInOutCubic,
    essential: true,
  });
  const timers = [
    setTimeout(onReveal, PULL_OUT_MS),
    setTimeout(
      () => map.flyTo({ ...cameraFor(map, to, padding), pitch: 42, duration: DIVE_MS, essential: true }),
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
