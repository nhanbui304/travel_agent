import { call, type Answer } from "./api";
import type { Money } from "./money";
import { dayColor, formatDayDate, placeName, type Activity, type Trip } from "./trip";

export type BookingKind = "flight" | "ride" | "stay" | "meal" | "ticket" | "other";
export type Kind = BookingKind | "expense" | "packing";

/** A booking, another cost or a thing to pack. Which fields it has depends on its kind; the server checks them. */
export type Extra = {
  id: string;
  kind: Kind;
  title: string;
  from_place?: string;
  to_place?: string;
  address?: string;
  lat?: number;
  lon?: number;
  /** Local, as printed on the ticket: "2027-01-05" and "15:00". */
  start_date?: string;
  start_time?: string;
  end_date?: string;
  end_time?: string;
  code?: string;
  amount?: number;
  currency?: string;
  /** Otherwise the amount is for everybody together. */
  per_person?: boolean;
  stop_id?: string;
  link?: string;
  note?: string;
  /** Chosen, but not booked yet. */
  pending?: boolean;
  /** Packing list. */
  group?: string;
  done?: boolean;
};
export type Draft = Omit<Extra, "id">;

export const BOOKING_KINDS: Record<BookingKind, string> = {
  flight: "Máy bay",
  ride: "Tàu xe",
  stay: "Chỗ ở",
  meal: "Nhà hàng",
  ticket: "Vé tham quan",
  other: "Khác",
};
export const isBooking = (item: Extra): item is Extra & { kind: BookingKind } => item.kind in BOOKING_KINDS;
export const isJourney = (kind: Kind) => kind === "flight" || kind === "ride";
/** Kinds that can belong to a stop of the plan. */
export const canLink = (kind: Kind) => kind === "meal" || kind === "ticket" || kind === "other";

const path = (trip: string, rest: string) => `/api/trips/${encodeURIComponent(trip)}/${rest}`;
export const readExtras = (trip: string): Promise<Answer<{ items: Extra[]; people: number }>> =>
  call("GET", path(trip, "extras"));
export const addExtras = (trip: string, items: Draft[]): Promise<Answer<{ items: Extra[] }>> =>
  call("POST", path(trip, "extras"), { items });
export const changeExtra = (trip: string, { id, ...item }: Extra): Promise<Answer<Extra>> =>
  call("PUT", path(trip, `extras/${id}`), item);
export const deleteExtra = (trip: string, id: string): Promise<Answer<object>> =>
  call("DELETE", path(trip, `extras/${id}`));
export const savePeople = (trip: string, people: number): Promise<Answer<{ people: number }>> =>
  call("PUT", path(trip, "people"), { people });

const utc = (date: string) => Date.parse(`${date}T00:00:00Z`);

/** Which day of the trip a date is; undefined outside the trip. */
export function dayOfDate(trip: Trip, date: string | undefined): number | undefined {
  if (!date || !trip.startDate) return undefined;
  const day = Math.round((utc(date) - utc(trip.startDate)) / 86_400_000) + 1;
  return trip.days.some((other) => other.day_number === day) ? day : undefined;
}

export function dateOfDay(trip: Trip, day: number): string | undefined {
  const start = trip.startDate ? utc(trip.startDate) : NaN;
  return Number.isNaN(start) ? undefined : new Date(start + (day - 1) * 86_400_000).toISOString().slice(0, 10);
}

/** "5/1" */
export const shortDate = (date: string) => {
  const [, month, day] = date.split("-").map(Number);
  return `${day}/${month}`;
};

const order = (a: Extra, b: Extra) =>
  (a.start_date ?? "9999").localeCompare(b.start_date ?? "9999") || (a.start_time ?? "").localeCompare(b.start_time ?? "");

export type BookingGroup = { key: string; title: string; note?: string; color?: string; items: Extra[] };

/** The bookings by the date they start, those without one last. */
export function groupBookings(trip: Trip, items: Extra[]): BookingGroup[] {
  const groups = new Map<string, BookingGroup>();
  for (const item of items.filter(isBooking).sort(order)) {
    const date = item.start_date;
    const key = date ?? "";
    const day = dayOfDate(trip, date);
    if (!groups.has(key)) {
      groups.set(key, {
        key,
        title: day ? `Ngày ${day}, ${formatDayDate(date, 1)}` : date ? formatDayDate(date, 1)! : "Chưa có ngày",
        note: date && !day ? "Ngoài ngày của chuyến" : undefined,
        color: day ? dayColor(trip.days.findIndex((other) => other.day_number === day)) : undefined,
        items: [],
      });
    }
    groups.get(key)!.items.push(item);
  }
  return [...groups.values()];
}

/** A booking among the stops of a day. */
export type DayLine = { item: Extra; time?: string; text: string };
export type Mark = { item: Extra; text: string; /** The stop is on another day than the booking. */ moved: boolean };
export type DayBookings = { top: DayLine[]; /** By the stop they come before, "" for after the last one. */ before: Record<string, DayLine[]> };

const route = ({ from_place, to_place }: Extra) => [from_place, to_place && `đến ${to_place}`].filter(Boolean).join(" ");

/** Where each booking shows in the plan. */
export function placeBookings(trip: Trip, items: Extra[]): { days: Record<number, DayBookings>; marks: Record<string, Mark[]> } {
  const days: Record<number, DayBookings> = Object.fromEntries(trip.days.map((day) => [day.day_number, { top: [], before: {} }]));
  const marks: Record<string, Mark[]> = {};
  const homes = new Map<string, { day: number; stop: Activity }>();
  for (const day of trip.days) for (const stop of day.activities) homes.set(stop.id, { day: day.day_number, stop });

  const put = (day: number | undefined, line: DayLine) => {
    if (!day) return;
    if (!line.time) return days[day].top.push(line);
    const stops = trip.days.find((other) => other.day_number === day)!.activities;
    const next = stops.find((stop) => stop.start_time && stop.start_time > line.time!)?.id ?? "";
    (days[day].before[next] ??= []).push(line);
  };

  for (const item of items.filter(isBooking).sort(order)) {
    const home = item.stop_id ? homes.get(item.stop_id) : undefined;
    const first = dayOfDate(trip, item.start_date);
    if (home) {
      const moved = item.start_date !== undefined && first !== home.day;
      const time = item.start_time !== home.stop.start_time ? item.start_time : undefined;
      const when = [moved && shortDate(item.start_date!), moved ? item.start_time : time].filter(Boolean).join(", ");
      const text = [item.pending ? "Định đặt" : "Đã đặt", when].filter(Boolean).join(" ");
      (marks[item.stop_id!] ??= []).push({ item, text, moved });
    } else if (item.kind === "stay") {
      if (!item.start_date) continue;
      const nights = item.end_date ? Math.round((utc(item.end_date) - utc(item.start_date)) / 86_400_000) : 0;
      for (const day of trip.days) {
        const night = Math.round((utc(dateOfDay(trip, day.day_number) ?? "") - utc(item.start_date)) / 86_400_000);
        const { top } = days[day.day_number];
        if (night === 0) top.push({ item, text: ["Nhận phòng", item.start_time, item.title].filter(Boolean).join(" ") });
        if (night > 0 && night < nights) top.push({ item, text: `Ở ${item.title}` });
        if (night === nights && item.end_date) top.push({ item, text: ["Trả phòng", item.end_time, item.title].filter(Boolean).join(" ") });
      }
    } else {
      put(first, { item, time: item.start_time, text: [item.title, route(item)].filter(Boolean).join(", ") });
      if (item.end_date && item.end_date !== item.start_date) {
        const text = isJourney(item.kind) ? [item.title, item.to_place && `tới ${item.to_place}`].filter(Boolean).join(" ") : `Hết ${item.title}`;
        put(dayOfDate(trip, item.end_date), { item, time: item.end_time, text });
      }
    }
  }
  for (const day of Object.values(days)) {
    for (const lines of Object.values(day.before)) lines.sort((a, b) => a.time!.localeCompare(b.time!));
  }
  return { days, marks };
}

/** Amounts by currency. Added up only where the rate is known. */
export type Sum = Record<string, number>;
export type CostLine = { id: string; /** A day of the trip rather than a booking. */ day?: number; name: string; sum: Sum };
export type CostPart = { key: string; name: string; sum: Sum; lines: CostLine[] };
export type Missing = { id: string; name: string; stop: boolean };
export type Cost = { /** Everything per person. */ total: Sum; parts: CostPart[]; missing: Missing[]; known: boolean };

const PARTS: { key: string; name: string; kinds: Kind[] }[] = [
  { key: "move", name: "Đi lại", kinds: ["flight", "ride"] },
  { key: "stay", name: "Chỗ ở", kinds: ["stay"] },
  { key: "visit", name: "Nhà hàng và vé", kinds: ["meal", "ticket", "other"] },
  { key: "expense", name: "Khoản khác", kinds: ["expense"] },
];

const add = (sum: Sum, more: Sum) => {
  for (const [currency, amount] of Object.entries(more)) sum[currency] = (sum[currency] ?? 0) + amount;
};

/** What the trip is expected to cost one person. */
export function tripCost(trip: Trip, items: Extra[], people: number): Cost {
  const total: Sum = {};
  const missing: Missing[] = [];
  let known = false;
  // The booking says what the place really costs, so its stop does not count again.
  const paid = new Set(items.flatMap((item) => (item.stop_id && item.amount !== undefined ? [item.stop_id] : [])));
  const priced = new Set<string>();

  const stops: CostPart = { key: "stops", name: "Các điểm trong lịch", sum: {}, lines: [] };
  for (const day of trip.days) {
    const sum: Sum = {};
    let any = false;
    for (const stop of day.activities) {
      if (paid.has(stop.id)) continue;
      const { price_min: min, price_max: max } = stop;
      if (min === undefined && max === undefined) {
        missing.push({ id: stop.id, name: placeName(stop), stop: true });
        continue;
      }
      any = true;
      priced.add(stop.id);
      add(sum, { [trip.money.currency]: ((min ?? max!) + (max ?? min!)) / 2 });
    }
    if (!any) continue;
    known = true;
    stops.lines.push({ id: `day-${day.day_number}`, day: day.day_number, name: `Ngày ${day.day_number}`, sum });
    add(stops.sum, sum);
  }

  const parts = PARTS.map(({ key, name, kinds }) => {
    const part: CostPart = { key, name, sum: {}, lines: [] };
    for (const item of items.filter((other) => kinds.includes(other.kind)).sort(order)) {
      if (item.amount === undefined) {
        // Its stop has a price, or is named already.
        if (!item.stop_id || !trip.days.some((day) => day.activities.some((stop) => stop.id === item.stop_id))) {
          missing.push({ id: item.id, name: item.title, stop: false });
        }
        continue;
      }
      known = true;
      const sum = { [item.currency ?? "VND"]: item.per_person ? item.amount : item.amount / people };
      part.lines.push({ id: item.id, name: item.title, sum });
      add(part.sum, sum);
    }
    return part;
  });
  const all = [stops, ...parts].filter((part) => part.lines.length > 0);
  for (const part of all) add(total, part.sum);
  return { total, parts: all, missing, known };
}

export const times = (sum: Sum, by: number): Sum =>
  Object.fromEntries(Object.entries(sum).map(([currency, amount]) => [currency, amount * by]));

/** In dong, or undefined when an amount cannot be converted. */
export function inDong(sum: Sum, { currency, rate }: Money): number | undefined {
  let dong = 0;
  for (const [unit, amount] of Object.entries(sum)) {
    if (unit === "VND") dong += amount;
    else if (unit === currency && rate) dong += amount * rate;
    else if (amount) return undefined;
  }
  return dong;
}

const whole = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 });
const cents = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 });
const oneDecimal = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
const unit = (currency: string) => (currency === "VND" ? "đ" : ` ${currency}`);

/** As typed: "320,5 SGD". */
export const exactPrice = (amount: number, currency = "VND") => `${cents.format(amount)}${unit(currency)}`;

/** Rounded, because it holds guesses: "~3.200.000đ", or "~200.000đ + 45 SGD" without a rate. */
export function roughly(sum: Sum, money: Money): string {
  const dong = inDong(sum, money);
  const round = (amount: number) => (amount ? Math.max(10_000, Math.round(amount / 10_000) * 10_000) : 0);
  if (dong !== undefined) return `~${whole.format(round(dong))}đ`;
  return `~${Object.entries(sum)
    .filter(([, amount]) => amount)
    .sort(([a]) => (a === "VND" ? -1 : 1))
    .map(([currency, amount]) => (currency === "VND" ? `${whole.format(round(amount))}đ` : exactPrice(Math.ceil(amount), currency)))
    .join(" + ")}`;
}

/** For a sign on the map: "1,5tr", "850k". */
export const compactDong = (dong: number) =>
  dong >= 999_500 ? `${oneDecimal.format(dong / 1_000_000)}tr` : `${whole.format(dong / 1000)}k`;

/** The same in the money of the country, for a trip abroad with a known rate. */
export function abroad(sum: Sum, money: Money): string | undefined {
  const dong = inDong(sum, money);
  if (money.currency === "VND" || !money.rate || dong === undefined) return undefined;
  return `~${exactPrice(Math.round(dong / money.rate), money.currency)}`;
}

/** "~3,2 triệu/người" */
export function shortTotal(sum: Sum, money: Money): string {
  const dong = inDong(sum, money);
  if (dong === undefined || dong < 1_000_000) return `${roughly(sum, money)}/người`;
  return `~${oneDecimal.format(dong / 1_000_000)} triệu/người`;
}
