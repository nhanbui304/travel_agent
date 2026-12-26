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

type TokenAnswer = { access_token?: string; expires_in?: number | string; scope?: string; error?: string };
type TokenClient = { requestAccessToken: () => void };
type Google = {
  accounts: {
    oauth2: {
      initTokenClient: (config: {
        client_id: string;
        scope: string;
        prompt: string;
        login_hint?: string;
        callback: (answer: TokenAnswer) => void;
        error_callback: (problem: { type: string }) => void;
      }) => TokenClient;
    };
  };
};
declare global {
  interface Window {
    google?: Google;
  }
}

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

let script: Promise<void> | null = null;
/** Google's sign-in window only opens right after a click, so its script has to be there before. */
export function loadGoogle(): Promise<void> {
  if (window.google) return Promise.resolve();
  script ??= new Promise((resolve, reject) => {
    const tag = document.createElement("script");
    tag.src = "https://accounts.google.com/gsi/client";
    tag.onload = () => resolve();
    tag.onerror = () => {
      script = null;
      tag.remove();
      reject(new CalendarProblem("Chưa kết nối được với Google. Kiểm tra mạng rồi thử lại nhé."));
    };
    document.head.append(tag);
  });
  return script;
}

let held: { token: string; until: number } | null = null;

function askToken(email?: string): Promise<string> {
  if (held && held.until > Date.now()) return Promise.resolve(held.token);
  return new Promise((resolve, reject) => {
    const no = (message: string) => reject(new CalendarProblem(message));
    window
      .google!.accounts.oauth2.initTokenClient({
        client_id: googleClientId()!,
        scope: SCOPE,
        // Asks for consent the first time only.
        prompt: "",
        login_hint: email,
        callback: ({ access_token: token, expires_in: seconds, scope, error }) => {
          if (error || !token || !scope?.split(" ").includes(SCOPE)) {
            return no("Bạn chưa cho phép nên app chưa thêm được vào Google Lịch.");
          }
          held = { token, until: Date.now() + (Number(seconds) - 60) * 1000 };
          resolve(token);
        },
        error_callback: ({ type }) =>
          no(
            type === "popup_failed_to_open"
              ? "Trình duyệt đã chặn cửa sổ của Google. Cho phép cửa sổ bật lên rồi bấm lại nhé."
              : "Cửa sổ của Google đã đóng trước khi xong. Bấm lại để thử lần nữa nhé.",
          ),
      })
      .requestAccessToken();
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
export async function addToGoogle({ id: trip, request, itinerary }: TripData, email?: string): Promise<Added> {
  // First, while the click still counts for opening the window.
  if (!window.google) await loadGoogle();
  const token = await askToken(email);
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
