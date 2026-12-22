import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearDraft, readDraft, saveDraft } from "./draft";
import { changedFields, describeEdit, dropTarget, gapAt, moveLocally, sendEdit } from "./edit";
import { loadTrip } from "./api";
import type { TripData } from "./trip";

const data = (): TripData => ({
  id: "t1",
  request: { destination: "Vũng Tàu" },
  itinerary: {
    notices: ["giữ nguyên"],
    days: [
      { day_number: 1, activities: [{ id: "a", title: "A" }, { id: "b", title: "B" }, { id: "c", title: "C" }], legs: [[1, 1], [2, 2]] },
      { day_number: 2, activities: [{ id: "d", title: "D" }] },
      { day_number: 3, activities: [] },
    ],
  },
});
const ids = (trip: TripData) => trip.itinerary.days!.map((day) => day.activities!.map((a) => a.id).join(""));

afterEach(() => vi.unstubAllGlobals());

describe("dropTarget", () => {
  const days = data().itinerary.days as never;
  it.each([
    ["a", "c", { day: 1, index: 2 }],
    ["c", "a", { day: 1, index: 0 }],
    ["a", "end-1", { day: 1, index: 2 }],
    ["a", "d", { day: 2, index: 0 }],
    ["a", "end-2", { day: 2, index: 1 }],
    ["a", "end-3", { day: 3, index: 0 }],
    ["a", "tab-2", { day: 2, index: 1 }],
  ])("%s onto %s", (active, over, expected) => {
    expect(dropTarget(days, active, over)).toEqual(expected);
  });
  it.each([["a", "a"], ["c", "end-1"], ["a", "tab-1"], ["a", "gone"], ["gone", "a"], ["a", null]])(
    "%s onto %s changes nothing",
    (active, over) => expect(dropTarget(days, active, over)).toBeNull(),
  );
});

describe("dropping on a day tab", () => {
  it("puts the stop where its time fits", () => {
    const days = [
      { day_number: 1, activities: [{ id: "a", title: "A", start_time: "10:00" }] },
      { day_number: 2, activities: [{ id: "b", title: "B", start_time: "09:00" }, { id: "c", title: "C", start_time: "12:00" }] },
    ] as never;
    expect(dropTarget(days, "a", "tab-2")).toEqual({ day: 2, index: 1 });
    expect(dropTarget(days, "a", "end-2")).toEqual({ day: 2, index: 2 });
  });
});

describe("gapAt", () => {
  // Stops of 100px with 20px between them, day after day.
  const tops: Record<string, number> = { a: 0, b: 120, c: 240, "end-1": 340, d: 500, "end-2": 600, "end-3": 700 };
  const rect = (id: string) => (id in tops ? { top: tops[id], bottom: tops[id] + 100 } : undefined);
  const days = data().itinerary.days as never;
  it.each([
    ["a", 10, null], // its own place
    ["a", 125, null], // right below itself
    ["a", 230, { day: 1, index: 1 }], // between b and c
    ["a", 345, { day: 1, index: 2 }],
    ["c", 130, { day: 1, index: 1 }],
    ["c", 5, { day: 1, index: 0 }],
    ["a", 490, { day: 2, index: 0 }],
    ["a", 610, { day: 2, index: 1 }],
    ["a", 720, { day: 3, index: 0 }],
  ])("%s held at %d", (active, y, expected) => {
    expect(dropTarget(days, active, gapAt(days, active, y, rect))).toEqual(expected);
  });
  it("only counts days that are shown", () => {
    expect(gapAt(days, "a", 900, (id) => (id === "d" || id.startsWith("end-") ? undefined : rect(id)))).toBe("c");
  });
});

it("names places in what it says about an edit", () => {
  const trip = data();
  trip.itinerary.days![0].activities![0].location = "Bạch Dinh";
  expect(describeEdit(trip, trip, { type: "remove", id: "a" })).toBe("Đã bỏ Bạch Dinh");
});

describe("moveLocally", () => {
  it("moves within and between days without touching the original", () => {
    const original = data();
    expect(ids(moveLocally(original, { type: "move", id: "a", day: 1, index: 2 }))).toEqual(["bca", "d", ""]);
    expect(ids(moveLocally(original, { type: "move", id: "a", day: 3, index: 0 }))).toEqual(["bc", "d", "a"]);
    expect(ids(original)).toEqual(["abc", "d", ""]);
  });
});

describe("changedFields", () => {
  const stop = { id: "a", title: "A", start_time: "08:00", end_time: "09:00", price_min: 1000, price_max: 2000 };
  const same = { title: "A", start: "08:00", stay: "60", priceMin: "1000", priceMax: "2000", note: "", locked: false };
  it("sends only what changed", () => {
    expect(changedFields(stop, same)).toEqual({});
    expect(changedFields(stop, { ...same, stay: "90", locked: true })).toEqual({ stay_minutes: 90, locked: true });
  });
  it("sends both prices when one changes, and null when cleared", () => {
    expect(changedFields(stop, { ...same, priceMax: "" })).toEqual({ price_min: 1000, price_max: null });
  });
  it("does not invent a stay for a stop that has none", () => {
    expect(changedFields({ id: "a", title: "A" }, { ...same, start: "", stay: "45", priceMin: "", priceMax: "" })).toEqual({});
  });
});

describe("sendEdit", () => {
  const op = { type: "remove", id: "a" } as const;
  it("returns the new trip and keeps the request", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ itinerary: { days: [] }, advice: null }))));
    expect(await sendEdit(data(), op)).toEqual({
      ok: true, data: { ...data(), itinerary: { days: [] } }, advice: null,
    });
  });
  it("shows the server's reason, or a general one", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "Ngày này đã đủ điểm" }), { status: 422 })));
    expect(await sendEdit(data(), op)).toEqual({ ok: false, message: "Ngày này đã đủ điểm" });
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: [{ loc: [] }] }), { status: 422 })));
    expect((await sendEdit(data(), op)) as { message: string }).toMatchObject({ message: "Chưa sửa được, thử lại nhé." });
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError(); }));
    expect(await sendEdit(data(), op)).toMatchObject({ ok: false });
  });
});

describe("draft", () => {
  beforeEach(() => localStorage.clear());
  it("round-trips, per trip, and clears", () => {
    expect(readDraft("t1")).toBeNull();
    saveDraft(data());
    expect(readDraft("t1")).toEqual(data());
    expect(readDraft("t2")).toBeNull();
    clearDraft("t1");
    expect(readDraft("t1")).toBeNull();
  });
  it("ignores a broken draft and a full or blocked storage", () => {
    localStorage.setItem("trip-draft:t1", "{oops");
    expect(readDraft("t1")).toBeNull();
    localStorage.setItem("trip-draft:t1", '{"id":"t1"}');
    expect(readDraft("t1")).toBeNull();
    vi.stubGlobal("localStorage", { getItem() { throw new Error(); }, setItem() { throw new Error(); }, removeItem() { throw new Error(); } });
    expect(readDraft("t1")).toBeNull();
    expect(saveDraft(data())).toBe(false);
    clearDraft("t1");
  });
});

it("loadTrip keeps the raw trip so nothing is lost when it is edited", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(data()))));
  expect(await loadTrip("t1")).toEqual({ status: "ok", data: data() });
});
