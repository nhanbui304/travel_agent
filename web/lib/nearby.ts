import type { Bounds } from "./mapCamera";
import { isMisfiled } from "./misfiled";
import type { NearKind, Spot } from "./spots";
import { kmBetween, nearestStop, sameName, type Trip } from "./trip";

/** The places on the map come with its tiles only from this zoom on. */
export const NEAR_ZOOM = 14;
export const NEAR_SOURCE = "openmaptiles";
export const NEAR_LAYER = "poi";
const MOST = 30;

/** What OpenStreetMap calls them, and what we do. */
const SORTS: Record<string, [NearKind, string]> = {
  viewpoint: ["photo", "Điểm ngắm cảnh"],
  attraction: ["photo", "Điểm tham quan"],
  artwork: ["photo", "Tác phẩm ngoài trời"],
  theme_park: ["photo", "Công viên giải trí"],
  museum: ["museum", "Bảo tàng"],
  gallery: ["museum", "Phòng tranh"],
  arts_centre: ["museum", "Trung tâm nghệ thuật"],
  hotel: ["stay", "Khách sạn"],
  hostel: ["stay", "Hostel"],
  guest_house: ["stay", "Nhà nghỉ, homestay"],
  bed_and_breakfast: ["stay", "Nhà nghỉ, homestay"],
  motel: ["stay", "Nhà nghỉ"],
  chalet: ["stay", "Nhà nghỉ, homestay"],
  supermarket: ["market", "Siêu thị"],
  marketplace: ["market", "Chợ"],
  mall: ["market", "Trung tâm thương mại"],
  department_store: ["market", "Trung tâm mua sắm"],
  convenience: ["shop", "Cửa hàng tiện lợi"],
};
/** Worth showing without a name too. */
const NAMELESS = new Set(["viewpoint", "convenience"]);

type Feature = { geometry: object; properties: Record<string, unknown> | null };
export type Nearby = { spots: Spot[]; center: { lat: number; lon: number } };

/** The places of these kinds in this part of the map, the best known of each kind first. */
export function readNearby(features: Feature[], kinds: NearKind[], [[west, south], [east, north]]: Bounds, inVietnam = true): Spot[] {
  const seen = new Set<string>();
  const count: Partial<Record<NearKind, number>> = {};
  const rank = ({ properties }: Feature) => Number(properties?.rank ?? 1000);
  return [...features]
    .sort((a, b) => rank(a) - rank(b))
    .flatMap(({ geometry, properties }) => {
      const sort = String(properties?.subclass ?? "");
      const [kind, what] = (Object.hasOwn(SORTS, sort) && SORTS[sort]) || [];
      if (!kind || !what || !kinds.includes(kind) || (count[kind] ?? 0) >= MOST) return [];
      const [lon, lat] = (geometry as { coordinates?: number[] }).coordinates ?? [];
      if (!(lon >= west && lon <= east && lat >= south && lat <= north)) return [];
      const called = String(properties?.["name:latin"] || properties?.name || "").trim();
      if (!called && !NAMELESS.has(sort)) return [];
      if (isMisfiled(sort, called, inVietnam)) return [];
      const name = called || what;
      // Neighbouring tiles both have what lies on their edge.
      const once = `${name}|${lat.toFixed(3)}|${lon.toFixed(3)}`;
      if (seen.has(once)) return [];
      seen.add(once);
      count[kind] = (count[kind] ?? 0) + 1;
      return [{ name, lat, lon, category: kind, from: "near" as const, key: `${sort}:${lat.toFixed(5)},${lon.toFixed(5)}`, what }];
    });
}

const SAME_KM = 0.15;

/** Without what is in the plan or the list already, and the ones closest to a stop first. */
export function besideTrip(spots: Spot[], trip: Trip, others: Spot[]): Spot[] {
  const known = [
    ...trip.days.flatMap((day) => day.activities.map(({ title, location, lat, lon }) => ({ names: [title, location ?? title], lat, lon }))),
    ...others.map(({ name, lat, lon }) => ({ names: [name], lat, lon })),
  ];
  const isKnown = (spot: Spot) =>
    known.some(({ names, lat, lon }) => names.some((name) => sameName(name, spot.name)) && (kmBetween({ lat, lon }, spot) ?? 0) < SAME_KM);
  return spots
    .filter((spot) => !isKnown(spot))
    .map((spot) => ({ ...spot, beside: nearestStop(trip, spot) }))
    .sort((a, b) => (a.beside?.km ?? 0) - (b.beside?.km ?? 0));
}

/** The same search in Google Maps, which knows more shops than the map does. */
export const searchNear = (words: string, { lat, lon }: { lat: number; lon: number }, zoom: number) =>
  `https://www.google.com/maps/search/${encodeURIComponent(words)}/@${lat.toFixed(6)},${lon.toFixed(6)},${zoom}z`;
