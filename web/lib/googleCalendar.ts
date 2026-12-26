import { call } from "./api";
import type { TripData } from "./trip";

// The browser talks to Google itself: the token stays in this page and is gone when it closes.
// The scope only reaches calendars this app has made, never the person's own.
const SCOPE = "https://www.googleapis.com/auth/calendar.app.created";
const API = "https://www.googleapis.com/calendar/v3/calendars";
const MARK = "didaydido";
/** Google slows down whoever writes faster. */
const AT_ONCE = 3;
const TRIES = 4;

type GoogleEvent = {
  id?: string;
  summary: string;
  start: { date?: string; dateTime?: string };
  extendedProperties?: { private?: Record<string, string> };
};
type Planned = { name: string; time_zone: string; start: string; events: GoogleEvent[] };

export type Added = { name: string; count: number; /** The calendar was there already. */ again: boolean; link: string };
export class CalendarProblem extends Error {}

/** Without it there is only the file. */
export const googleClientId = () => process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID || null;

/** The button that leads to the calendar. Without Google it saves the file at once. */
export const calendarWord = () => (googleClientId() ? "Lưu lịch" : "Tải lịch");

const WAITING = "google-calendar-trip";
/** Where Google sends the person back to. The same address has to stand in the Google Cloud settings. */
const RETURN_PATH = "/google-calendar";

type Waiting = { state: string; trip: TripData; back: string };
export type Arrival = { trip: TripData; back: string; problem: string | null };

let held: { token: string; until: number } | null = null;
/** The permission lasts an hour, and only in this page. */
export const mayWrite = () => !!held && held.until > Date.now();

/** Leaves for Google in this same tab: browsers and ad blockers stop windows, never this. */
export function askGoogle(trip: TripData, back: string, email?: string): void {
  const state = crypto.randomUUID();
  try {
    sessionStorage.setItem(WAITING, JSON.stringify({ state, trip, back } satisfies Waiting));
  } catch {
    throw new CalendarProblem("Trình duyệt này không cho app nhớ chuyến khi sang Google. Bạn tải file lịch thay nhé.");
  }
  const ask = new URLSearchParams({
    client_id: googleClientId()!,
    redirect_uri: location.origin + RETURN_PATH,
    response_type: "token",
    scope: SCOPE,
    state,
    ...(email && { login_hint: email }),
  });
  location.assign(`https://accounts.google.com/o/oauth2/v2/auth?${ask}`);
}

let arrival: Arrival | null | undefined;
/** What Google answered, or null when nobody was sent there from this tab. */
export function arrive(): Arrival | null {
  // Read once: React may ask twice, and the answer must not stay in the address.
  if (arrival !== undefined) return arrival;
  const answer = new URLSearchParams(location.hash.slice(1));
  history.replaceState(null, "", location.pathname);
  let waiting: Waiting | null = null;
  try {
    waiting = JSON.parse(sessionStorage.getItem(WAITING) ?? "null");
    sessionStorage.removeItem(WAITING);
  } catch {
    // Then there is no trip to add.
  }
  // Another state means that this answer was not asked for here.
  if (!waiting || answer.get("state") !== waiting.state) return (arrival = null);
  const token = answer.get("access_token");
  const allowed = token && answer.get("scope")?.split(" ").includes(SCOPE);
  if (allowed) held = { token, until: Date.now() + (Number(answer.get("expires_in")) - 60) * 1000 };
  return (arrival = {
    trip: waiting.trip,
    back: waiting.back,
    problem: allowed ? null : "Bạn chưa cho phép nên app chưa thêm được vào Google Lịch.",
  });
}

class GoogleError extends Error {
  constructor(readonly status: number) {
    super(`Google ${status}`);
  }
}

async function ask<T>(token: string, method: string, url: string, body?: object): Promise<T> {
  for (let turn = 1; ; turn++) {
    const response = await fetch(url, {
      method,
      headers: { Authorization: `Bearer ${token}`, ...(body && { "Content-Type": "application/json" }) },
      body: body && JSON.stringify(body),
    });
    if (response.ok) return (response.status === 204 ? null : await response.json()) as T;
    const reason = (await response.json().catch(() => null))?.error?.errors?.[0]?.reason ?? "";
    const wait = response.status === 429 || response.status >= 500 || /rateLimitExceeded/i.test(reason);
    if (!wait || turn === TRIES) throw new GoogleError(response.status);
    await new Promise((resolve) => setTimeout(resolve, 500 * 2 ** turn));
  }
}

const isGone = (error: unknown) => error instanceof GoogleError && [404, 410].includes(error.status);

const KEY = "google-calendars";
const remembered = (): Record<string, string> => {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "{}");
  } catch {
    return {};
  }
};
function remember(trip: string, calendar: string): void {
  try {
    localStorage.setItem(KEY, JSON.stringify({ ...remembered(), [trip]: calendar }));
  } catch {
    // Then the next time makes a new calendar.
  }
}

/** The calendar made for this trip before, or a new one when it was deleted or belongs to another account. */
async function calendarFor(token: string, trip: string, { name, time_zone }: Planned) {
  const known = remembered()[trip];
  const about = { summary: name, timeZone: time_zone };
  if (known) {
    try {
      await ask(token, "PATCH", `${API}/${encodeURIComponent(known)}`, about);
      return { id: known, again: true };
    } catch (error) {
      if (!isGone(error) && !(error instanceof GoogleError && error.status === 403)) throw error;
    }
  }
  const { id } = await ask<{ id: string }>(token, "POST", API, { ...about, description: "Tạo từ app Đi đây đi đó" });
  remember(trip, id);
  return { id, again: false };
}

async function eventsIn(token: string, events: string): Promise<GoogleEvent[]> {
  const found: GoogleEvent[] = [];
  let page = "";
  do {
    const answer = await ask<{ items?: GoogleEvent[]; nextPageToken?: string }>(
      token, "GET", `${events}?maxResults=2500${page && `&pageToken=${encodeURIComponent(page)}`}`,
    );
    found.push(...(answer.items ?? []));
    page = answer.nextPageToken ?? "";
  } while (page);
  return found;
}

async function fewAtOnce(jobs: (() => Promise<unknown>)[]): Promise<void> {
  const left = [...jobs];
  await Promise.all(
    Array.from({ length: AT_ONCE }, async () => {
      for (let job = left.shift(); job; job = left.shift()) await job();
    }),
  );
}

/**
 * Puts the trip into a Google calendar of its own. Again for the same trip it changes, adds and removes
 * its own events there; whatever the person wrote into that calendar stays.
 */
export async function addToGoogle({ id: trip, request, itinerary }: TripData): Promise<Added> {
  if (!held) throw new CalendarProblem("Google cần bạn cho phép lại. Bấm thêm lần nữa nhé.");
  const { token } = held;
  const planned = await call<Planned>("POST", "/api/plan/calendar", { request, itinerary });
  if (!planned.ok) throw new CalendarProblem(planned.message);
  try {
    const { id, again } = await calendarFor(token, trip, planned.body);
    const url = `${API}/${encodeURIComponent(id)}/events`;
    const markOf = (event: GoogleEvent) => event.extendedProperties?.private?.[MARK];
    const old = new Map<string, string>();
    const extra: string[] = [];
    for (const event of again ? await eventsIn(token, url) : []) {
      const mark = markOf(event);
      if (!mark || !event.id) continue;
      if (old.has(mark)) extra.push(event.id);
      else old.set(mark, event.id);
    }
    await fewAtOnce(
      planned.body.events.map((event) => {
        const known = old.get(markOf(event)!);
        old.delete(markOf(event)!);
        return () => ask(token, known ? "PUT" : "POST", known ? `${url}/${encodeURIComponent(known)}` : url, event);
      }),
    );
    await fewAtOnce(
      [...old.values(), ...extra].map((gone) => async () => {
        await ask(token, "DELETE", `${url}/${encodeURIComponent(gone)}`).catch((error) => {
          if (!isGone(error)) throw error;
        });
      }),
    );
    const [year, month, day] = planned.body.start.split("-").map(Number);
    return {
      name: planned.body.name,
      count: planned.body.events.length,
      again,
      link: `https://calendar.google.com/calendar/r/week/${year}/${month}/${day}`,
    };
  } catch (error) {
    if (error instanceof GoogleError && error.status === 401) held = null;
    console.warn("google calendar", error);
    throw new CalendarProblem("Google chưa nhận đủ lịch. Bấm lại để thêm tiếp, các mục không bị lặp đâu.");
  }
}
