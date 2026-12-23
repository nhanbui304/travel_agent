import type { PlaceSummary } from "./api";
import type { Kind } from "./spots";
import { indexByTime, parseTrip, placeName, type Activity, type Day, type Leg, type TripData } from "./trip";

export type EditOp =
  | { type: "move"; id: string; day: number; index: number }
  | { type: "remove"; id: string }
  | ({ type: "update"; id: string } & Changes)
  | ({ type: "replace"; id: string } & ChosenPlace)
  | { type: "arrange"; day: number; order: string[] }
  | { type: "arrange_trip"; days: string[][] }
  | {
      type: "late";
      day: number;
      stops: { id: string; start_time: string | null; stay_minutes: number }[];
      /** Without a day, it goes to the other places. */
      dropped: { id: string; day: number | null; index: number | null }[];
    }
  | {
      type: "add";
      day: number;
      /** Without one, the server puts it where it fits best. */
      index?: number;
      place_id?: string;
      title?: string;
      /** These two only for a place found on the web. */
      category?: Kind;
      address?: string;
      start_time?: string;
      lat?: number;
      lon?: number;
    };

/** A saved place by its id, any other by where it is. */
export type ChosenPlace =
  | { place_id: string }
  | { title: string; category: Kind; lat: number; lon: number };

export const chosenPlace = (place: PlaceSummary): ChosenPlace =>
  place.place_id
    ? { place_id: place.place_id }
    : { title: place.name, category: place.category as Kind, lat: place.lat!, lon: place.lon! };

export type Changes = {
  title?: string;
  note?: string;
  locked?: boolean;
  must?: boolean;
  start_time?: string;
  stay_minutes?: number;
  price_min?: number | null;
  price_max?: number | null;
};

export type Advice = {
  verdict: "good" | "ok" | "bad";
  reasons: string[];
  suggestion: { day: number; index: number; text: string } | null;
};

export type EditResult =
  | { ok: true; data: TripData; advice: Advice | null }
  | { ok: false; message: string };

const FAILED = "Chưa sửa được, thử lại nhé.";

export async function sendEdit(data: TripData, op: EditOp): Promise<EditResult> {
  try {
    const response = await fetch("/api/plan/edit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ request: data.request, itinerary: data.itinerary, op }),
    });
    const body = await response.json();
    if (!response.ok) {
      return { ok: false, message: typeof body?.detail === "string" ? body.detail : FAILED };
    }
    return { ok: true, data: { ...data, itinerary: body.itinerary }, advice: body.advice };
  } catch {
    return { ok: false, message: FAILED };
  }
}

export type DropTarget = { day: number; index: number };

/**
 * Where a dragged stop lands. `over` is another stop, "end-<day>" below a day's last stop,
 * or "tab-<day>". Null when nothing would change. The index counts without the dragged stop.
 */
export function dropTarget(days: Day[], active: string, over: string | null): DropTarget | null {
  const find = (id: string | null) => {
    for (const day of days) {
      const index = day.activities.findIndex((activity) => activity.id === id);
      if (index >= 0) return { day, index };
    }
  };
  const from = find(active);
  if (!from || !over) return null;
  const zone = /^(end|tab)-(\d+)$/.exec(over);
  if (zone) {
    const day = days.find((candidate) => candidate.day_number === Number(zone[2]));
    if (!day) return null;
    if (day !== from.day) {
      const { start_time } = from.day.activities[from.index];
      return { day: day.day_number, index: zone[1] === "tab" ? indexByTime(day, start_time) : day.activities.length };
    }
    const last = day.activities.length - 1;
    return zone[1] === "tab" || from.index === last ? null : { day: day.day_number, index: last };
  }
  const to = find(over);
  if (!to || over === active) return null;
  return { day: to.day.day_number, index: to.index };
}

/**
 * The drop zone of the gap between stops nearest to the pointer, in the terms of `dropTarget`.
 * `rectOf` gives where a stop or "end-<day>" is on screen, or nothing when it is not shown.
 */
export function gapAt(
  days: Day[],
  active: string,
  y: number,
  rectOf: (id: string) => { top: number; bottom: number } | undefined,
): string | null {
  let best: { distance: number; id: string } | null = null;
  const consider = (edge: number | undefined, id: string) => {
    if (edge === undefined) return;
    const distance = Math.abs(edge - y);
    if (!best || distance < best.distance) best = { distance, id };
  };
  for (const day of days) {
    const ids = day.activities.map((activity) => activity.id);
    const from = ids.indexOf(active);
    // Below its own place, a stop lands after the one it is over, so the gap belongs to the stop above it.
    ids.forEach((id, index) => consider(rectOf(id)?.top, from >= 0 && index > from ? ids[index - 1] : id));
    const end = `end-${day.day_number}`;
    if (!ids.length) consider(rectOf(end)?.top, end);
    else consider(rectOf(ids[ids.length - 1])?.bottom, from >= 0 ? ids[ids.length - 1] : end);
  }
  return best && (best as { id: string }).id;
}

/** Show a move at once, before the server has worked out the new times. */
export function moveLocally(data: TripData, op: Extract<EditOp, { type: "move" }>): TripData {
  const days = (data.itinerary.days ?? []) as Day[];
  const moved = days.flatMap((day) => day.activities).find((activity) => activity.id === op.id);
  if (!moved) return data;
  return {
    ...data,
    itinerary: {
      ...data.itinerary,
      days: days.map((day) => {
        const had = day.activities.includes(moved);
        if (!had && day.day_number !== op.day) return day;
        const activities = day.activities.filter((activity) => activity !== moved);
        if (day.day_number === op.day) activities.splice(op.index, 0, moved);
        return { ...day, activities, legs: [] as Leg[] };
      }),
    },
  };
}

export const DEFAULT_STAY = 45;

const toMinutes = (clock: string) => {
  const [hours, minutes] = clock.split(":").map(Number);
  return hours * 60 + minutes;
};

export function stayMinutes(activity: Activity): number {
  if (!activity.start_time || !activity.end_time) return DEFAULT_STAY;
  const stay = toMinutes(activity.end_time) - toMinutes(activity.start_time);
  return stay > 0 ? stay : DEFAULT_STAY;
}

export type StopFields = {
  title: string;
  start: string;
  stay: string;
  priceMin: string;
  priceMax: string;
  note: string;
  locked: boolean;
};

export const fieldsOf = (activity: Activity): StopFields => ({
  title: activity.title,
  start: activity.start_time ?? "",
  stay: String(stayMinutes(activity)),
  priceMin: activity.price_min?.toString() ?? "",
  priceMax: activity.price_max?.toString() ?? "",
  note: activity.note ?? "",
  locked: activity.locked ?? false,
});

export function changedFields(activity: Activity, fields: StopFields): Changes {
  const old = fieldsOf(activity);
  const price = (text: string) => (text.trim() === "" ? null : Number(text));
  return {
    ...(fields.title !== old.title && { title: fields.title }),
    ...(fields.start && fields.start !== old.start && { start_time: fields.start }),
    ...(fields.stay && fields.stay !== old.stay && { stay_minutes: Number(fields.stay) }),
    ...((fields.priceMin !== old.priceMin || fields.priceMax !== old.priceMax) && {
      price_min: price(fields.priceMin),
      price_max: price(fields.priceMax),
    }),
    ...(fields.note !== old.note && { note: fields.note }),
    ...(fields.locked !== old.locked && { locked: fields.locked }),
  };
}

const dayOf = (data: TripData, id: string) =>
  parseTrip(data).days.find((day) => day.activities.some((stop) => stop.id === id));
const nameOf = (stop: Activity | undefined, fallback: string) => (stop ? placeName(stop) : fallback);

/** One line saying what was done, for the card shown after an edit. */
export function describeEdit(before: TripData, after: TripData, op: EditOp): string {
  if (op.type === "add") {
    const day = parseTrip(after).days.find((candidate) => candidate.day_number === op.day);
    const added = day?.activities.find((stop) => !dayOf(before, stop.id));
    return `Đã thêm ${nameOf(added, "điểm mới")} vào ngày ${op.day}`;
  }
  if (op.type === "arrange_trip") return "Đã sắp lại cả chuyến";
  if (op.type === "late") return `Đã dời giờ ngày ${op.day}`;
  if (op.type === "arrange") return `Đã sắp lại ngày ${op.day}`;
  const day = dayOf(before, op.id);
  const title = nameOf(day?.activities.find((stop) => stop.id === op.id), "điểm này");
  if (op.type === "remove") return `Đã bỏ ${title}`;
  if (op.type === "replace") {
    const next = dayOf(after, op.id)?.activities.find((stop) => stop.id === op.id);
    return `Đã đổi ${title} thành ${nameOf(next, "điểm khác")}`;
  }
  if (op.type === "move" && op.day !== day?.day_number) return `Đã chuyển ${title} sang ngày ${op.day}`;
  return op.type === "move" ? `Đã dời ${title}` : `Đã sửa ${title}`;
}
