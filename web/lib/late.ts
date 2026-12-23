import { call, type Answer } from "./api";
import { stayMinutes, type EditOp } from "./edit";
import { dateOfDay } from "./extras";
import type { Day, Trip, TripData } from "./trip";

type Brief = { id: string; title: string; start_time: string | null };
export type LatePlan = {
  stops: (Brief & { stay_minutes: number; old_start: string | null; old_stay: number })[];
  /** Those there is no time for, with the later day where they fit. */
  dropped: (Brief & { day: number | null; index: number | null })[];
  problems: string[];
  estimated: boolean;
};

const minutesOf = (clock: string) => {
  const [hours, minutes] = clock.split(":").map(Number);
  return hours * 60 + minutes;
};
const clockOf = (minutes: number) =>
  `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
const LAST = 23 * 60 + 55;

/** The day of the trip that it is now, where the traveller is. */
export function todayOf(trip: Trip, now: Date): number | undefined {
  const two = (part: number) => String(part).padStart(2, "0");
  const date = `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
  return trip.days.find((day) => dateOfDay(trip, day.day_number) === date)?.day_number;
}

/** The stop they are most likely on the way to: the first that should not be over yet. */
export function nextStop(day: Day, now: Date | null): string {
  const timed = day.activities.filter((stop) => stop.start_time);
  const at = now ? now.getHours() * 60 + now.getMinutes() : 0;
  return (timed.find((stop) => minutesOf(stop.start_time!) + stayMinutes(stop) > at) ?? timed.at(-1))?.id ?? "";
}

/** When they get to this stop: so much later than planned, or after the way there when they leave only now. */
export function arrival(day: Day, id: string, by: number | Date): string {
  const index = day.activities.findIndex((stop) => stop.id === id);
  if (typeof by === "number") return clockOf(Math.min(LAST, minutesOf(day.activities[index]?.start_time ?? "00:00") + by));
  const way = index > 0 ? (day.legs[index - 1]?.[0] ?? 0) : 0;
  return clockOf(Math.min(LAST, Math.ceil((by.getHours() * 60 + by.getMinutes() + way) / 5) * 5));
}

export const planLate = (
  { request, itinerary }: TripData,
  ask: { day: number; next: string; start: string; keep: string[]; must: string[] },
): Promise<Answer<LatePlan>> => call("POST", "/api/plan/late", { request, itinerary, ...ask });

export const lateOp = (day: number, { stops, dropped }: LatePlan): EditOp => ({
  type: "late",
  day,
  stops: stops.map(({ id, start_time, stay_minutes }) => ({ id, start_time, stay_minutes })),
  dropped: dropped.map(({ id, day: to, index }) => ({ id, day: to, index })),
});
