import { cityName, sameCity, type SavedPlace } from "./favourites";
import { unusedOptions, type Activity, type PlaceOption, type Trip } from "./trip";

export const KINDS = {
  sight: "Tham quan",
  photo: "Chụp hình",
  museum: "Bảo tàng",
  food: "Quán ăn",
  cafe: "Cà phê",
  stay: "Khách sạn",
  market: "Siêu thị, chợ",
  shop: "Tiện lợi",
};
export type Kind = keyof typeof KINDS;
export const isKind = (text: string | undefined): text is Kind => text !== undefined && Object.hasOwn(KINDS, text);

/** Of these the trip has none of its own. They are read from the map around what is on the screen. */
export const NEAR_KINDS = ["photo", "museum", "stay", "market", "shop"] as const;
export type NearKind = (typeof NEAR_KINDS)[number];
export const isNear = (kind: Kind): kind is NearKind => (NEAR_KINDS as readonly Kind[]).includes(kind);

/** Of a stop or another place. What nobody sorted is something to see, unless it is a meal. */
export const kindOf = ({ category, is_meal }: Pick<Activity, "category" | "is_meal">): Kind =>
  isKind(category) ? category : is_meal ? "food" : "sight";

export type SpotSource = "saved" | "trip" | "loved" | "near";
/** A place that is not in the plan, on the right and on the map. */
export type Spot = PlaceOption & {
  from: SpotSource;
  loved?: number;
  /** For one from the map, which has no place_id and often shares its name with others. */
  key?: string;
  /** More exactly than its kind: "Chợ". */
  what?: string;
  beside?: { name: string; day: number; km: number };
};

export const spotKey = (spot: PlaceOption & { key?: string }) => `spot:${spot.place_id ?? spot.key ?? spot.name}`;

/** A museum among the sights of the trip counts for both. */
export const isOf = (spot: Spot, kinds: Kind[]) =>
  kinds.includes(kindOf(spot)) || (kinds.includes("museum") && /^bảo tàng/i.test(spot.name));

/** Each place once: those the person saved first, then those that came with the trip, then what others love. */
export function spotsOf(trip: Trip, saved: SavedPlace[], loved: SavedPlace[]): Spot[] {
  const here = saved.filter((place) => sameCity(place.city, trip.destination));
  const all: Spot[] = [
    ...here.map((place) => ({ ...place, from: "saved" as const })),
    ...trip.options.map((place) => ({ ...place, from: "trip" as const })),
    ...loved.map((place) => ({ ...place, from: "loved" as const })),
  ];
  const seen = new Set<string>();
  const once = all.filter((spot) => !seen.has(spotKey(spot)) && seen.add(spotKey(spot)));
  return unusedOptions({ ...trip, options: once }) as Spot[];
}

export const sourceTitle = (from: SpotSource, spots: Spot[], city: string) =>
  ({
    saved: `Bạn đã lưu ở ${cityName(city)}`,
    trip: "Hợp với chuyến này",
    loved: spots.some(({ loved }) => loved) ? "Được yêu thích ở đây" : "Được đánh giá cao ở đây",
    near: "Quanh đây trên bản đồ",
  })[from];
