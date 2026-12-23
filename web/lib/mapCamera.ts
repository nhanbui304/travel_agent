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

export type Bounds = [[west: number, south: number], [east: number, north: number]];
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
  // Between panels of different widths the middle of the map is not the middle of what is seen.
  if (pins.length === 1 && padding.left === padding.right) return { center: [pins[0].lon, pins[0].lat], zoom: maxZoom };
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

const RETURN_MS = 900;

/** Back to the pins from wherever the map was dragged to. */
export function returnTo(map: MapLike, pins: Pin[], padding: Padding, calm: boolean): void {
  if (calm) showPins(map, pins, padding);
  else if (pins.length) {
    map.easeTo({ ...cameraFor(map, pins, padding), pitch: 0, duration: RETURN_MS, easing: easeInOutCubic, essential: true });
  }
}

type Size = { width: number; height: number };

const AROUND_KM = 80;
const KM_PER_DEGREE = 111.32;

const join = (a: Bounds, b: Bounds): Bounds => [
  [Math.min(a[0][0], b[0][0]), Math.min(a[0][1], b[0][1])],
  [Math.max(a[1][0], b[1][0]), Math.max(a[1][1], b[1][1])],
];

// The web's usual map projection: the world is a square from 0 to 1.
const toX = (lon: number) => (lon + 180) / 360;
const toY = (lat: number) => (1 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / Math.PI) / 2;
const toLon = (x: number) => Math.max(-180, Math.min(180, x * 360 - 180));
const toLat = (y: number) => {
  const inside = Math.max(0, Math.min(1, y));
  return (Math.atan(Math.sinh(Math.PI * (1 - 2 * inside))) * 180) / Math.PI;
};

/** What a map of this size shows when the camera fits these pins. */
function seenWith(map: MapLike, pins: Pin[], padding: Padding, { width, height }: Size): Bounds {
  const { center, zoom } = cameraFor(map, pins, padding);
  const [lon, lat] = Array.isArray(center) ? center : [(center as { lng: number }).lng, (center as { lat: number }).lat];
  const world = 512 * 2 ** zoom;
  const [x, y, dx, dy] = [toX(lon), toY(lat), width / 2 / world, height / 2 / world];
  return [[toLon(x - dx), toLat(y + dy)], [toLon(x + dx), toLat(y - dy)]];
}

/**
 * How far the map may be dragged: the whole trip and 80 km around it. Where the list covers half the map, showing
 * a long trip or a day of it takes more than that, so those views always fit in too. Null without any pins.
 */
export function tripArea(map: MapLike, trip: Trip, padding: Padding, size: Size): Bounds | null {
  const pins = pinsForDay(trip, "all");
  if (!pins.length) return null;
  const lons = pins.map((pin) => pin.lon);
  const lats = pins.map((pin) => pin.lat);
  const [south, north] = [Math.min(...lats), Math.max(...lats)];
  const dLat = AROUND_KM / KM_PER_DEGREE;
  // A degree of longitude is shortest far from the equator.
  const dLon = dLat / Math.cos((Math.min(80, Math.max(Math.abs(south), Math.abs(north))) * Math.PI) / 180);
  const around: Bounds = [
    [Math.max(-180, Math.min(...lons) - dLon), Math.max(-85, south - dLat)],
    [Math.min(180, Math.max(...lons) + dLon), Math.min(85, north + dLat)],
  ];
  return [pins, ...trip.days.map((day) => pinsForDay(trip, day.day_number))]
    .filter((shown) => shown.length)
    .reduce((area, shown) => join(area, seenWith(map, shown, padding, size)), around);
}

/** Whether a view lies in an area. A view that fits exactly may be off by a rounding error. */
export function isWithin([[w, s], [e, n]]: Bounds, [[west, south], [east, north]]: Bounds): boolean {
  const slack = Math.max(east - west, north - south) / 500;
  return w >= west - slack && s >= south - slack && e <= east + slack && n <= north + slack;
}

/** Whether a pin whose tip is at this pixel can be seen on a map of this size. */
export function isSeen({ x, y }: { x: number; y: number }, { width, height }: Size): boolean {
  // The middle of the sign, which stands above its tip.
  const middle = y - 20;
  return x >= 0 && x <= width && middle >= 0 && middle <= height;
}

export const DESCENT_MS = 2800;

/** Come down from the whole country to the pins. Returns a function that stops the move where it is. */
export function descend(
  map: MapLike,
  pins: Pin[],
  { onReveal, onEnd, padding = PADDING }: { onReveal: () => void; onEnd?: () => void; padding?: Padding },
): () => void {
  map.resize();
  map.flyTo({ ...cameraFor(map, pins, padding), duration: DESCENT_MS, curve: 1.5, essential: true });
  const timers = [
    // The pins come up while the camera slows down.
    setTimeout(onReveal, DESCENT_MS - 500),
    setTimeout(() => onEnd?.(), DESCENT_MS),
  ];
  return () => {
    timers.forEach(clearTimeout);
    map.stop();
  };
}

/**
 * Pull out until both days fit, swap the pins, then dive into the new day.
 * Returns a function that stops the move where it is; `onEnd` is then not called.
 */
export function runDayTransition(
  map: MapLike,
  from: Pin[],
  to: Pin[],
  { reducedMotion, onReveal, onEnd, padding = PADDING }: {
    reducedMotion: boolean;
    onReveal: () => void;
    onEnd?: () => void;
    padding?: Padding;
  },
): () => void {
  if (!to.length) {
    onReveal();
    onEnd?.();
    return () => {};
  }
  // A canvas that no longer fits its box shows blank tiles while moving.
  map.resize();
  if (reducedMotion) {
    onReveal();
    showPins(map, to, padding);
    onEnd?.();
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
    setTimeout(() => map.flyTo({ ...cameraFor(map, to, padding), duration: DIVE_MS, essential: true }), DIVE_AT_MS),
    setTimeout(() => onEnd?.(), FLIGHT_MS),
  ];
  return () => {
    timers.forEach(clearTimeout);
    map.stop();
  };
}
