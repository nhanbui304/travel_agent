import { call, type Answer } from "./api";
import { findCity } from "./cities";
import type { CityChoice, PlanForm } from "./jobs";
import { keyHeaders } from "./ownKeys";

export type Pace = "relaxed" | "balanced" | "packed";
export type TransportChoice = "motorbike" | "car" | "transit" | "walk" | "taxi";

/** What is known about the trip being planned. Shared by chat, summary card and manual form. */
export type TripDraft = {
  destination: string;
  country: string | null;
  num_days: number | null;
  start_date: string | null;
  pace: Pace;
  transport: TransportChoice | null;
  arrive_time: string | null;
  leave_time: string | null;
};

export type DraftAnswer = {
  draft: TripDraft;
  reply: string;
  complete: boolean;
  cities: CityChoice | null;
};

export const EMPTY_DRAFT: TripDraft = {
  destination: "",
  country: null,
  num_days: null,
  start_date: null,
  pace: "balanced",
  transport: null,
  arrive_time: null,
  leave_time: null,
};

export const PACES: { value: Pace; label: string }[] = [
  { value: "relaxed", label: "Thong thả" },
  { value: "balanced", label: "Vừa phải" },
  { value: "packed", label: "Đi nhiều" },
];

export const TRANSPORTS: { value: "" | "motorbike" | "car" | "transit"; label: string }[] = [
  { value: "", label: "Tùy nơi đến" },
  { value: "motorbike", label: "Xe máy" },
  { value: "car", label: "Ô tô" },
  { value: "transit", label: "Công cộng" },
];

export const TRANSPORT_HINT = "Công cộng gồm metro, xe buýt và đi bộ.";

const KEPT = "plan-form";
const PACE_SET = new Set<string>(["relaxed", "balanced", "packed"]);
const TRANSPORT_SET = new Set<string>(["motorbike", "car", "transit", "walk", "taxi"]);
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$/;
const WEEKDAYS = ["Chủ nhật", "Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy"];

export const paceLabel = (pace: Pace): string => PACES.find((item) => item.value === pace)?.label ?? "Vừa phải";

export function transportLabel(transport: TransportChoice | null): string {
  if (!transport) return "Tùy nơi đến";
  if (transport === "motorbike") return "Xe máy";
  if (transport === "car") return "Ô tô";
  if (transport === "transit") return "Công cộng";
  if (transport === "taxi") return "Taxi";
  return "Đi bộ";
}

/** Strips trailing seconds from Python time strings ("09:30:00" -> "09:30"). */
export const shortTime = (value: string | null | undefined): string | null =>
  value && TIME_RE.test(value.trim()) ? value.trim().slice(0, 5) : null;

/** Applies only the fields the server changed compared to what was sent, preserving concurrent local edits. */
export function mergeDraft(current: TripDraft, sent: TripDraft, received: TripDraft): TripDraft {
  const pick = <K extends keyof TripDraft>(key: K): TripDraft[K] =>
    received[key] !== sent[key] ? received[key] : current[key];
  return {
    destination: pick("destination"),
    country: pick("country"),
    num_days: pick("num_days"),
    start_date: pick("start_date"),
    pace: pick("pace"),
    transport: pick("transport"),
    arrive_time: pick("arrive_time"),
    leave_time: pick("leave_time"),
  };
}

/** Keeps only the 8 fields accepted by POST /api/trip-draft (extra keys return 422). */
export function cleanDraft(raw: Partial<Record<keyof TripDraft, unknown>>): TripDraft {
  const destination = typeof raw.destination === "string" ? raw.destination.trim().slice(0, 100) : "";
  const country = typeof raw.country === "string" && raw.country.trim().length > 0 && raw.country.trim().length <= 2
    ? raw.country.trim()
    : null;
  const days = typeof raw.num_days === "number" ? raw.num_days : typeof raw.num_days === "string" && raw.num_days ? Number(raw.num_days) : null;
  const num_days = days !== null && Number.isInteger(days) && days >= 1 && days <= 14 ? days : null;
  const start_date = typeof raw.start_date === "string" && DATE_RE.test(raw.start_date.trim()) ? raw.start_date.trim() : null;
  const pace: Pace = typeof raw.pace === "string" && PACE_SET.has(raw.pace) ? (raw.pace as Pace) : "balanced";
  const transport: TransportChoice | null =
    typeof raw.transport === "string" && TRANSPORT_SET.has(raw.transport) ? (raw.transport as TransportChoice) : null;
  const arrive_time = shortTime(typeof raw.arrive_time === "string" ? raw.arrive_time : null);
  const leave_time = shortTime(typeof raw.leave_time === "string" ? raw.leave_time : null);
  return { destination, country, num_days, start_date, pace, transport, arrive_time, leave_time };
}

/** Builds the request body expected by POST /api/jobs and POST /api/trips/empty. */
export function toPlanForm(draft: TripDraft): PlanForm {
  const destination = draft.destination.trim();
  const city = findCity(destination);
  const country = draft.country || (city ? (city.country ?? "VN") : undefined);
  const arrive = shortTime(draft.arrive_time);
  const leave = shortTime(draft.leave_time);
  return {
    destination,
    num_days: draft.num_days!,
    start_date: draft.start_date!,
    pace: draft.pace,
    transport: draft.transport ?? null,
    ...(country && { country }),
    ...(arrive && { arrive_time: arrive }),
    ...(leave && { leave_time: leave }),
  };
}

export async function sendDraft(text: string, draft: TripDraft): Promise<Answer<DraftAnswer>> {
  const answer = await call<DraftAnswer>("POST", "/api/trip-draft", { text: text.slice(0, 500), draft: cleanDraft(draft) }, keyHeaders());
  if (!answer.ok) return answer;
  return { ok: true, body: { ...answer.body, draft: cleanDraft(answer.body.draft) } };
}

export type DraftOrigin = "chat" | "form";
export type KeptDraft = { draft: TripDraft; from: DraftOrigin };

export function keepDraft(draft: TripDraft, from: DraftOrigin): void {
  try {
    sessionStorage.setItem(KEPT, JSON.stringify({ draft: cleanDraft(draft), from }));
  } catch {
    // The page starts empty after signing in when storage is unavailable.
  }
}

/** Restores a draft kept across sign-in. Drops a past start day for chat, or moves it to today for the form. */
export function readDraft(today: string): KeptDraft | null {
  try {
    const raw = sessionStorage.getItem(KEPT);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    const isWrapped = parsed && typeof parsed.draft === "object" && parsed.draft !== null;
    const from: DraftOrigin = isWrapped && parsed.from === "chat" ? "chat" : "form";
    const source = (isWrapped ? parsed.draft : parsed) as Partial<Record<keyof TripDraft, unknown>>;
    const draft = cleanDraft(source);
    const hasAnything = Boolean(
      draft.destination || draft.num_days !== null || draft.start_date || draft.transport || draft.pace !== "balanced" || draft.arrive_time || draft.leave_time,
    );
    if (!hasAnything) return null;
    if (draft.start_date && draft.start_date < today) {
      draft.start_date = from === "chat" ? null : today;
    }
    return { draft, from };
  } catch {
    return null;
  }
}

/** Once the trip exists, the next one starts with an empty draft. */
export function forgetForm(): void {
  try {
    sessionStorage.removeItem(KEPT);
  } catch {
    // Nothing was kept then either.
  }
}

function addDays(iso: string, days: number): string {
  const date = new Date(`${iso}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** This Saturday (today if today is Saturday), based on Vietnam's date. */
export function thisWeekend(today: string): string {
  const day = new Date(`${today}T12:00:00Z`).getUTCDay();
  return addDays(today, (6 - day + 7) % 7);
}

/** Next Monday, based on Vietnam's date. */
export function nextMonday(today: string): string {
  const day = new Date(`${today}T12:00:00Z`).getUTCDay();
  return addDays(today, (1 - day + 7) % 7 || 7);
}

/** "Thứ Bảy, 26/12/2026" */
export function formatStartDate(iso: string | null): string {
  if (!iso || !DATE_RE.test(iso)) return "Chưa chọn";
  const date = new Date(`${iso}T12:00:00Z`);
  if (Number.isNaN(date.getTime())) return iso;
  return `${WEEKDAYS[date.getUTCDay()]}, ${date.getUTCDate()}/${date.getUTCMonth() + 1}/${date.getUTCFullYear()}`;
}

export function formatFlightTimes(arrive: string | null, leave: string | null): string {
  const parts = [arrive && `Hạ cánh ${arrive}`, leave && `bay về ${leave}`].filter(Boolean) as string[];
  if (!parts.length) return "Chưa chọn";
  const joined = parts.join(", ");
  return joined[0].toUpperCase() + joined.slice(1);
}
