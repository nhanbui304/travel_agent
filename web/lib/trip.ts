// Shapes saved by src/travel_agent/services/trip_codec.py. Empty fields are left out there.
export type Activity = {
  id: string;
  note?: string;
  locked?: boolean;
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
  rating?: number;
  reviews?: number;
  distance_km?: number;
};

export type Trip = {
  id: string;
  destination: string;
  startDate?: string;
  days: Day[];
  options: PlaceOption[];
};

/** The trip as the server sent it. Edits send it back whole, so unknown fields survive. */
export type TripData = {
  id: string;
  /** Missing on a trip that only lives in this browser. */
  access?: { role: "owner" | "edit" | "view"; sign_in_to_edit: boolean };
  version?: number;
  request: { destination?: string; start_date?: string };
  itinerary: {
    start_date?: string;
    days?: Partial<Day>[];
    options?: PlaceOption[];
    notices?: string[];
  };
};

export type DaySelection = number | "all";

const list = <T>(value: unknown): T[] => (Array.isArray(value) ? (value as T[]) : []);

export function parseTrip(json: unknown): Trip {
  const data = json as TripData | null;
  if (!data?.id || !data.request || !data.itinerary) throw new Error("Not a trip");
  return {
    id: data.id,
    destination: data.request.destination ?? "",
    startDate: data.itinerary.start_date ?? data.request.start_date,
    days: list<Partial<Day>>(data.itinerary.days).map((day, index) => ({
      day_number: day.day_number ?? index + 1,
      title: day.title ?? "",
      activities: list<Activity>(day.activities).map((activity, position) => ({
        ...activity,
        id: activity.id ?? `${day.day_number ?? index + 1}-${position}`,
      })),
      legs: list<Leg>(day.legs),
      warnings: list<string>(day.warnings),
    })),
    options: list<PlaceOption>(data.itinerary.options),
  };
}

// Same colours as DAY_COLORS in src/travel_agent/ui/trip_board.py.
const DAY_COLORS = ["#1f6f5c", "#1d4ed8", "#b91c1c", "#334155", "#9d174d"];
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
  const same = (a: string, b: string) =>
    a.localeCompare(b, "vi", { sensitivity: "accent" }) === 0;
  const names = [activity.title, activity.location ?? ""].map((name) => name.trim()).filter(Boolean);
  return (activity.description ?? "")
    .replace(/^\s*\d{1,2}[:hH]\d{2}(:\d{2})?\s*[-–—:|]?\s*/, "")
    .split("|")
    .map((part) => {
      let text = part.trim();
      for (const name of names) {
        if (same(text.slice(0, name.length), name)) {
          text = text.slice(name.length).replace(/^[\s\-–—:,.·]+/, "");
        }
      }
      return text;
    })
    .filter(Boolean)
    .join(". ");
}
