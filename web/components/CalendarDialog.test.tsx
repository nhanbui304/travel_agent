import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { TripData } from "@/lib/trip";

const SCOPE = "https://www.googleapis.com/auth/calendar.app.created";
const DATA = { id: "t1", request: { destination: "Vũng Tàu" }, itinerary: { days: [] } } as unknown as TripData;
const event = (mark: string, summary = mark) => ({ summary, start: {}, end: {}, extendedProperties: { private: { didaydido: mark } } });

/** What is in the person's Google account. */
let calendars: Record<string, Record<string, ReturnType<typeof event> | { summary: string }>>;
let planned: ReturnType<typeof event>[];
let answer: { access_token?: string; expires_in?: number; scope?: string; error?: string };
let slow: number;
let made: number;
const asked = vi.fn();

function google(method: string, path: string, body: never): [number, unknown] {
  const [, id, , eventId] = path.split("/").slice(3);
  if (!id) {
    calendars[`c${++made}`] = {};
    return [200, { id: `c${made}` }];
  }
  const events = calendars[id];
  if (!events) return [404, {}];
  if (method === "PATCH") return [200, {}];
  if (method === "GET") return [200, { items: Object.entries(events).map(([key, value]) => ({ id: key, ...value })) }];
  if (slow-- > 0) return [403, { error: { errors: [{ reason: "rateLimitExceeded" }] } }];
  if (method === "DELETE") delete events[eventId];
  else events[eventId ?? `e${++made}`] = body;
  return [method === "DELETE" ? 204 : 200, {}];
}

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_GOOGLE_CLIENT_ID", "client");
  localStorage.clear();
  [calendars, planned, slow, made] = [{}, [event("a"), event("b")], 0, 0];
  answer = { access_token: "token", expires_in: 3600, scope: SCOPE };
  asked.mockClear();
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  window.google = {
    accounts: {
      oauth2: {
        initTokenClient: (config) => {
          asked(config);
          return { requestAccessToken: () => config.callback(answer) };
        },
      },
    },
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    const body = init.body ? JSON.parse(init.body as string) : null;
    if (url === "/api/plan/calendar") return Response.json({ name: "Vũng Tàu 20/12/2026", time_zone: "Asia/Ho_Chi_Minh", start: "2026-12-20", events: planned });
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer token");
    const [status, reply] = google(init.method!, new URL(url).pathname, body as never);
    return new Response(status === 204 ? null : JSON.stringify(reply), { status });
  }));
});
afterEach(() => {
  cleanup();
  delete window.google;
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

async function add() {
  cleanup();
  const { default: CalendarDialog } = await import("./CalendarDialog");
  render(<CalendarDialog data={DATA} email="me@example.com" onClose={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Thêm vào Google Lịch" }));
}
const names = (id: string) => Object.values(calendars[id]).map(({ summary }) => summary).sort();

it("makes one calendar for the trip with every stop in it", async () => {
  await add();
  expect((await screen.findByRole("status")).textContent).toContain("Đã tạo nhóm lịch “Vũng Tàu 20/12/2026” với 2 mục");
  expect(names("c1")).toEqual(["a", "b"]);
  expect(asked.mock.calls[0][0]).toMatchObject({ client_id: "client", scope: SCOPE, login_hint: "me@example.com" });
  expect(screen.getByRole("link", { name: "Mở Google Lịch" }).getAttribute("href")).toMatch(/week\/2026\/12\/20$/);
});

it("updates that calendar the next time, and leaves what the person wrote there", async () => {
  await add();
  await screen.findByRole("status");
  calendars.c1.own = { summary: "Gọi taxi" };
  planned = [event("a", "a mới"), event("c")];
  await add();
  expect((await screen.findByRole("status")).textContent).toContain("Đã cập nhật");
  expect(Object.keys(calendars)).toEqual(["c1"]);
  expect(names("c1")).toEqual(["Gọi taxi", "a mới", "c"]);
  // The permission of a moment ago still counts.
  expect(asked).toHaveBeenCalledOnce();
});

it("makes a new calendar when the old one was deleted", async () => {
  await add();
  await screen.findByRole("status");
  delete calendars.c1;
  await add();
  expect((await screen.findByRole("status")).textContent).toContain("Đã tạo");
  expect(Object.values(calendars)).toHaveLength(1);
});

it("waits when Google asks to slow down", async () => {
  slow = 1;
  await add();
  await screen.findByRole("status", {}, { timeout: 3000 });
  expect(names("c1")).toEqual(["a", "b"]);
});

it("says so when it is not allowed, and writes nothing", async () => {
  answer = { error: "access_denied" };
  await add();
  expect((await screen.findByRole("alert")).textContent).toContain("Bạn chưa cho phép");
  expect(calendars).toEqual({});
  expect(screen.getByRole("button", { name: "Thêm vào Google Lịch" })).toBeTruthy();
});
