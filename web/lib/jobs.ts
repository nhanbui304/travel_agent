import { call, type Answer } from "./api";
import { keyHeaders } from "./ownKeys";
import type { TripData } from "./trip";

export type Step = "research" | "places" | "plan" | "routes" | "stops" | "done" | "failed";

/** A trip being made. The server does one step each time runJob is called. */
export type Job = {
  id: string;
  kind: "plan" | "tour";
  destination: string;
  step: Step;
  busy: boolean;
  trip_id: string | null;
  error: string | null;
};

export type PlanForm = {
  destination: string;
  num_days: number;
  start_date: string;
  pace: string;
  /** Null leaves it to what is usual there. */
  transport: string | null;
  /** Two letters, when this page already knows the country. */
  country?: string;
  /** Landing on the first day and take-off on the last one, "10:30". */
  arrive_time?: string;
  leave_time?: string;
};

/** Cities to choose from, when a country too big for one trip was typed. */
export type CityChoice = { country: string; choose: string[] };

const path = (id: string) => `/api/jobs/${encodeURIComponent(id)}`;

export const startPlan = (form: PlanForm): Promise<Answer<{ id: string } | CityChoice>> => 
  call("POST", "/api/jobs", form, keyHeaders());
/** A trip without stops, to plan by hand. */
export const startEmpty = (form: PlanForm): Promise<Answer<{ id: string } | CityChoice>> =>
  call("POST", "/api/trips/empty", form, keyHeaders());
export const startTour = (form: FormData): Promise<Answer<{ id: string }>> => 
  call("POST", "/api/jobs/tour", form, keyHeaders());
export const runJob = (id: string): Promise<Answer<Job>> => 
  call("POST", `${path(id)}/run`, undefined, keyHeaders());
export const readJob = (id: string): Promise<Answer<Job>> => call("GET", path(id));
export const listJobs = (): Promise<Answer<{ jobs: Job[] }>> => call("GET", "/api/jobs");
/** Plans by AI that are left for free: this week, and today, which is never more. */
export type Quota = { remaining: number; weekly: number; today?: number };
export const readQuota = (): Promise<Answer<Quota>> => call("GET", "/api/quota");

export function quotaText({ remaining, weekly, today = remaining }: Quota): string {
  if (!remaining) return "Tuần này hết lượt AI lập lịch miễn phí, thứ Hai có lượt mới. Tự xếp lịch thì không giới hạn.";
  if (!today) return "Hôm nay hết lượt AI lập lịch miễn phí, mai có lượt mới. Tự xếp lịch thì không giới hạn.";
  return `AI lập lịch miễn phí: hôm nay còn ${today} lượt, tuần này còn ${remaining}/${weekly}.`;
}

export type TripSummary = {
  id: string;
  destination: string;
  num_days: number;
  start_date: string;
  created_at: string;
  updated_at: string;
  role: "owner" | "edit" | "view";
  owner?: string;
};

/** What to call each trip, by id. Of the trips to one place the oldest keeps the bare name, the next is "(1)". */
export function tripNames(trips: TripSummary[]): Map<string, string> {
  const seen = new Map<string, number>();
  const oldestFirst = [...trips].sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at));
  return new Map(
    oldestFirst.map(({ id, destination }) => {
      const name = destination.trim() || "Chuyến đi";
      const key = name.normalize("NFC").toLowerCase();
      const before = seen.get(key) ?? 0;
      seen.set(key, before + 1);
      return [id, before ? `${name} (${before})` : name];
    }),
  );
}

export const listTrips = (): Promise<Answer<{ trips: TripSummary[] }>> => call("GET", "/api/trips");
export const deleteTrip = (id: string): Promise<Answer<object>> =>
  call("DELETE", `/api/trips/${encodeURIComponent(id)}`);
export const keepTrip = ({ request, itinerary }: TripData): Promise<Answer<{ id: string }>> =>
  call("POST", "/api/trips", { request, itinerary });
