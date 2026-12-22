import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { pinsForDay, runDayTransition, type MapLike, type Pin } from "./mapCamera";
import { parseTrip } from "./trip";

const pin = (key: string, lat: number, lon: number): Pin => ({
  key, day: 1, order: 1, lat, lon, title: key, color: "#1f6f5c",
});
const from = [pin("1-0", 10.3, 107.0), pin("1-1", 10.4, 107.1)];
const to = [pin("2-0", 10.5, 107.2), pin("2-1", 10.6, 107.3)];

function fakeMap() {
  const calls: [string, { duration?: number; pitch?: number }][] = [];
  const record = (name: string) => (options: object) => void calls.push([name, options]);
  const map: MapLike = {
    easeTo: record("easeTo"),
    flyTo: record("flyTo"),
    jumpTo: record("jumpTo"),
    resize: () => {},
    stop: () => void calls.push(["stop", {}]),
    cameraForBounds: () => ({ center: [107, 10], zoom: 12 }),
  };
  return { map, calls };
}

describe("pinsForDay", () => {
  const trip = parseTrip({
    id: "t", request: {}, itinerary: { days: [
      { day_number: 1, activities: [{ title: "A", lat: 10, lon: 107 }, { title: "B" }, { title: "C", lat: 11, lon: 107 }] },
      { day_number: 2, activities: [{ title: "D", lat: 0, lon: 0 }] },
    ] },
  });
  it("skips stops without coordinates but keeps their numbering", () => {
    expect(pinsForDay(trip, 1).map((p) => [p.key, p.order])).toEqual([["1-0", 1], ["1-2", 3]]);
  });
  it("returns every day for the overview", () => {
    expect(pinsForDay(trip, "all").map((p) => p.key)).toEqual(["1-0", "1-2", "2-0"]);
  });
});

describe("runDayTransition", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  it("pulls out, reveals the new day, dives in, then levels", () => {
    const { map, calls } = fakeMap();
    const onReveal = vi.fn();
    runDayTransition(map, from, to, { reducedMotion: false, onReveal });
    expect(calls.map((c) => [c[0], c[1].duration])).toEqual([["easeTo", 650]]);
    vi.advanceTimersByTime(649);
    expect(onReveal).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(onReveal).toHaveBeenCalledOnce();
    vi.advanceTimersByTime(150);
    expect(calls[1]).toMatchObject(["flyTo", { duration: 900 }]);
    vi.advanceTimersByTime(900);
    expect(calls[2]).toMatchObject(["easeTo", { pitch: 0, duration: 400 }]);
  });

  it("does nothing more once cancelled", () => {
    const { map, calls } = fakeMap();
    const cancel = runDayTransition(map, from, to, { reducedMotion: false, onReveal: vi.fn() });
    vi.advanceTimersByTime(700);
    cancel();
    const count = calls.length;
    vi.advanceTimersByTime(5000);
    expect(calls).toHaveLength(count);
  });

  it("jumps straight there for reduced motion", () => {
    const { map, calls } = fakeMap();
    const onReveal = vi.fn();
    runDayTransition(map, from, to, { reducedMotion: true, onReveal });
    expect(calls.map((c) => c[0])).toEqual(["jumpTo"]);
    expect(onReveal).toHaveBeenCalledOnce();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("leaves the camera alone when the new day has no pins", () => {
    const { map, calls } = fakeMap();
    const onReveal = vi.fn();
    runDayTransition(map, from, [], { reducedMotion: false, onReveal });
    expect(calls).toEqual([]);
    expect(onReveal).toHaveBeenCalledOnce();
  });
});
