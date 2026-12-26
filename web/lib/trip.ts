import type { Money } from "./money";

// Shapes saved by src/travel_agent/services/trip_codec.py. Empty fields are left out there.
export type Activity = {
  id: string;
  note?: string;
  locked?: boolean;
  /** Not to be given up when a day runs late. */
  must?: boolean;
  title: string;
  description?: string;
  start_time?: string;
  end_time?: string;
  location?: string;
  is_meal?: boolean;
  lat?: number;
  lon?: number;
  place_id?: string;
  rating?: number;
  reviews?: number;
  thumbnail?: string;
  category?: string;
  price_min?: number;
  price_max?: number;
  /** Somebody typed the price, so it is not a guess. */
  price_own?: boolean;
};

export type Leg = [minutes: number, km: number] | null;

export type Day = {
  day_number: number;
  title: string;
  activities: Activity[];
  legs: Leg[];
  warnings: string[];
};

export type PlaceOption = {
  name: string;
  place_id?: string;
  lat?: number;
  lon?: number;
  thumbnail?: string;
  category?: string;
  rating?: number;
  reviews?: number;
  distance_km?: number;
  address?: string;
  /** The article that names it, for a place found on the web: its position is only roughly right. */
  source_url?: string;
};

export type Trip = {
  id: string;
  destination: string;
  startDate?: string;
  transport?: string;
  money: Money;
  days: Day[];
  options: PlaceOption[];
};

/** The trip as the server sent it. Edits send it back whole, so unknown fields survive. */
export type TripData = {
  id: string;
  /** Missing on a trip that only lives in this browser. */
  access?: { role: "owner" | "edit" | "view"; sign_in_to_edit: boolean };
  version?: number;
  request: {
    destination?: string;
    start_date?: string;
    transport?: string;
    currency?: string;
    rate?: number | null;
    rate_date?: string;
  };
  itinerary: {
    start_date?: string;
    days?: Partial<Day>[];
    options?: PlaceOption[];
    notices?: string[];
  };
};

export type DaySelection = number | "all";

export const sameName = (a: string, b: string) => a.trim().localeCompare(b.trim(), "vi", { sensitivity: "accent" }) === 0;
const list = <T>(value: unknown): T[] => (Array.isArray(value) ? (value as T[]) : []);

export function parseTrip(json: unknown): Trip {
  const data = json as TripData | null;
  if (!data?.id || !data.request || !data.itinerary) throw new Error("Not a trip");
  const destination = data.request.destination ?? "";
  return {
    id: data.id,
    destination,
    startDate: data.itinerary.start_date ?? data.request.start_date,
    transport: data.request.transport,
    money: {
      currency: data.request.currency || "VND",
      rate: data.request.rate ?? undefined,
      rateDate: data.request.rate_date || undefined,
    },
    days: list<Partial<Day>>(data.itinerary.days).map((day, index) => ({
      day_number: day.day_number ?? index + 1,
      title: day.title ?? "",
      activities: list<Activity>(day.activities).map((activity, position) => ({
        ...activity,
        // The city itself says nothing about which place is meant.
        location: activity.location && !sameName(activity.location, destination) ? activity.location.trim() : undefined,
        id: activity.id ?? `${day.day_number ?? index + 1}-${position}`,
      })),
      legs: list<Leg>(day.legs),
      warnings: list<string>(day.warnings),
    })),
    options: list<PlaceOption>(data.itinerary.options),
  };
}

export const inPlan = (trip: Trip, place: PlaceOption): boolean =>
  trip.days.some((day) =>
    day.activities.some((stop) => (place.place_id && stop.place_id === place.place_id) || sameName(placeName(stop), place.name)),
  );

/** The other places that are not in the plan yet. */
export const unusedOptions = (trip: Trip): PlaceOption[] => trip.options.filter((option) => !inPlan(trip, option));

type Somewhere = { lat?: number; lon?: number };
/** In a straight line. Undefined when one of the two is not on the map. */
export function kmBetween(a: Somewhere, b: Somewhere): number | undefined {
  if (a.lat === undefined || a.lon === undefined || b.lat === undefined || b.lon === undefined) return undefined;
  const rad = Math.PI / 180;
  return 6371 * rad * Math.hypot((a.lon - b.lon) * Math.cos(((a.lat + b.lat) / 2) * rad), a.lat - b.lat);
}

/** The stop closest to a place in a straight line. */
export function nearestStop(trip: Trip, { lat, lon }: PlaceOption): { name: string; day: number; km: number } | undefined {
  if (lat === undefined || lon === undefined) return undefined;
  return trip.days
    .flatMap((day) =>
      day.activities.flatMap((stop) => {
        const km = kmBetween(stop, { lat, lon });
        return km === undefined ? [] : [{ name: placeName(stop), day: day.day_number, km }];
      }),
    )
    .sort((a, b) => a.km - b.km)[0];
}

/** What a stop is called: the place itself where it is known, otherwise what the plan calls it. */
export const placeName = (activity: Pick<Activity, "title" | "location">) => activity.location || activity.title;

/** What the plan says to do there, when it says more than the place's name. */
export const planText = (activity: Pick<Activity, "title" | "location">): string | undefined =>
  sameName(activity.title, placeName(activity)) ? undefined : activity.title;

export type DayPart = "Sáng" | "Trưa" | "Chiều" | "Tối";

export function dayPart(clock: string | undefined): DayPart | undefined {
  if (!clock) return undefined;
  return clock < "11:00" ? "Sáng" : clock < "13:30" ? "Trưa" : clock < "18:00" ? "Chiều" : "Tối";
}

const MEALS: Record<DayPart, string> = { Sáng: "Bữa sáng", Trưa: "Bữa trưa", Chiều: "Ăn chiều", Tối: "Bữa tối" };
export function mealName(clock: string | undefined): string {
  const part = dayPart(clock);
  return part ? MEALS[part] : "Bữa ăn";
}

/** Where a stop fits among a day's stops by its start time; at the end when that is unknown. */
export function indexByTime(day: Day, clock: string | undefined): number {
  const index = clock ? day.activities.findIndex((other) => (other.start_time ?? "") > clock) : -1;
  return index < 0 ? day.activities.length : index;
}

/** "7 điểm, 13,1 km"; "hơn" when part of the way is not known. */
export function daySummary(day: Day): string {
  const known = day.legs.filter((leg) => leg !== null);
  const km = known.reduce((sum, leg) => sum + leg[1], 0);
  const whole = known.length >= day.activities.length - 1;
  return `${day.activities.length} điểm${known.length ? `, ${whole ? "" : "hơn "}${formatKm(km)}` : ""}`;
}

export const TRANSPORT: Record<string, string> = {
  motorbike: "đi xe máy",
  car: "đi ô tô",
  walk: "đi bộ",
  transit: "đi metro và đi bộ",
  taxi: "đi taxi",
};

/** "20/12 đến 22/12, đi xe máy" */
export function tripSummary({ startDate, days, transport }: Trip): string {
  const short = (day: number) => formatDayDate(startDate, day)?.split(", ")[1];
  const [first, last] = [short(1), short(days.length)];
  const when = !first || !days.length ? `${days.length} ngày` : days.length > 1 ? `${first} đến ${last}` : first;
  return [when, transport && TRANSPORT[transport]].filter(Boolean).join(", ");
}

/** Google serves its photos in whatever size the address asks for. */
export const photoUrl = (url: string | undefined, width: number, height: number): string | undefined =>
  httpsUrl(url)?.replace(/^(https:\/\/lh\d\.googleusercontent\.com\/.*=)w\d+-h\d+/, `$1w${width}-h${height}`);

const DAY_COLORS = ["#C8202B", "#0B4F9E", "#0E7A4B", "#6B3FA0", "#B4500A"];
/** Used where no single day is chosen. */
export const ALL_DAYS_COLOR = "#3B4853";
export const dayColor = (index: number) => DAY_COLORS[index % DAY_COLORS.length];

const oneDecimal = new Intl.NumberFormat("vi-VN", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const upToOneDecimal = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
const whole = new Intl.NumberFormat("vi-VN");

export const formatKm = (km: number) => `${upToOneDecimal.format(km)} km`;

export function formatRating(rating: number, reviews?: number): string {
  const score = oneDecimal.format(rating);
  if (reviews === undefined) return score;
  const count = reviews >= 1000 ? `${upToOneDecimal.format(reviews / 1000)}k` : `${reviews}`;
  return `${score} (${count})`;
}

export function formatPrice(min?: number, max?: number): string | undefined {
  if (min === undefined && max === undefined) return undefined;
  if (!max && !min) return "Miễn phí";
  const low = min ?? max!;
  const high = max ?? min!;
  return low === high ? `${whole.format(low)}đ` : `${whole.format(low)}–${whole.format(high)}đ`;
}

/** "Thứ Sáu, 25/12" for the nth day of the trip. */
export function formatDayDate(startDate: string | undefined, dayNumber: number): string | undefined {
  const start = startDate ? new Date(`${startDate}T00:00:00Z`) : undefined;
  if (!start || Number.isNaN(start.getTime())) return undefined;
  start.setUTCDate(start.getUTCDate() + dayNumber - 1);
  const weekday = new Intl.DateTimeFormat("vi-VN", { weekday: "long", timeZone: "UTC" }).format(start);
  return `${weekday}, ${start.getUTCDate()}/${start.getUTCMonth() + 1}`;
}

export function httpsUrl(url: string | undefined): string | undefined {
  if (!url || !URL.canParse(url)) return undefined;
  return new URL(url).protocol === "https:" ? url : undefined;
}

/** What the description says beyond the time, title and place name it often repeats. */
export function extraDescription(
  activity: Pick<Activity, "title" | "location" | "description">,
): string {
  const names = [activity.title, activity.location ?? ""].map((name) => name.trim()).filter(Boolean);
  return (activity.description ?? "")
    .replace(/^\s*\d{1,2}[:hH]\d{2}(:\d{2})?\s*[-–—:|]?\s*/, "")
    .split("|")
    .map((part) => {
      let text = part.trim();
      for (const name of names) {
        if (sameName(text.slice(0, name.length), name)) {
          text = text.slice(name.length).replace(/^[\s\-–—:,.·]+/, "");
        }
      }
      return text;
    })
    .filter(Boolean)
    .join(". ");
}
