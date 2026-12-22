import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  descend,
  isSeen,
  isWithin,
  keepView,
  pinsForDay,
  returnTo,
  runDayTransition,
  takeView,
  tripArea,
  type MapLike,
  type Pin,
} from "./mapCamera";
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

describe("descend", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  it("comes down without tilting, shows the pins and says when it is there", () => {
    const { map, calls } = fakeMap();
    const onReveal = vi.fn();
    const onEnd = vi.fn();
    descend(map, to, { onReveal, onEnd });
    expect(calls).toEqual([["flyTo", expect.not.objectContaining({ pitch: expect.anything() })]]);
    expect(onReveal).not.toHaveBeenCalled();
    vi.advanceTimersByTime(2300);
    expect(onReveal).toHaveBeenCalledOnce();
    expect(onEnd).not.toHaveBeenCalled();
    vi.advanceTimersByTime(500);
    expect(onEnd).toHaveBeenCalledOnce();
    expect(calls).toHaveLength(1);
  });

  it("stops where it is", () => {
    const { map, calls } = fakeMap();
    const onReveal = vi.fn();
    const onEnd = vi.fn();
    descend(map, to, { onReveal, onEnd })();
    vi.advanceTimersByTime(5000);
    expect(onEnd).not.toHaveBeenCalled();
    expect(onReveal).not.toHaveBeenCalled();
    expect(calls.map(([name]) => name)).toEqual(["flyTo", "stop"]);
  });
});

it("hands a view to the next page once, and only for a short while", () => {
  vi.useFakeTimers();
  const view = { center: [108, 16] as [number, number], zoom: 5 };
  expect(takeView()).toBeNull();
  keepView(view);
  expect(takeView()).toEqual(view);
  expect(takeView()).toBeNull();
  keepView(view);
  vi.advanceTimersByTime(20_000);
  expect(takeView()).toBeNull();
  vi.useRealTimers();
});

describe("runDayTransition", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  it("pulls out, reveals the new day and dives in without tilting", () => {
    const { map, calls } = fakeMap();
    const onReveal = vi.fn();
    const onEnd = vi.fn();
    runDayTransition(map, from, to, { reducedMotion: false, onReveal, onEnd });
    expect(calls.map((c) => [c[0], c[1].duration])).toEqual([["easeTo", 600]]);
    vi.advanceTimersByTime(599);
    expect(onReveal).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(onReveal).toHaveBeenCalledOnce();
    vi.advanceTimersByTime(80);
    expect(calls[1]).toMatchObject(["flyTo", { duration: 950 }]);
    expect(calls[1][1].pitch).toBeUndefined();
    expect(onEnd).not.toHaveBeenCalled();
    vi.advanceTimersByTime(5000);
    expect(onEnd).toHaveBeenCalledOnce();
    expect(calls).toHaveLength(2);
  });

  it("does nothing more once cancelled", () => {
    const { map, calls } = fakeMap();
    const onEnd = vi.fn();
    const cancel = runDayTransition(map, from, to, { reducedMotion: false, onReveal: vi.fn(), onEnd });
    vi.advanceTimersByTime(700);
    cancel();
    const count = calls.length;
    vi.advanceTimersByTime(5000);
    expect(calls).toHaveLength(count);
    expect(onEnd).not.toHaveBeenCalled();
  });

  it("jumps straight there for reduced motion", () => {
    const { map, calls } = fakeMap();
    const onReveal = vi.fn();
    const onEnd = vi.fn();
    runDayTransition(map, from, to, { reducedMotion: true, onReveal, onEnd });
    expect(onEnd).toHaveBeenCalledOnce();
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

describe("the area the map may be dragged in", () => {
  const size = { width: 400, height: 400 };
  const none = { top: 0, bottom: 0, left: 0, right: 0 };
  const trip = (...places: [lat: number, lon: number][]) =>
    parseTrip({
      id: "t", request: {},
      itinerary: { days: places.map(([lat, lon], i) => ({ day_number: i + 1, activities: [{ title: "A", lat, lon }] })) },
    });

  it("is the whole trip and about 80 km on every side", () => {
    const [[west, south], [east, north]] = tripArea(fakeMap().map, trip([10, 107], [11, 108]), none, size)!;
    expect([south, north].map((n) => n.toFixed(2))).toEqual(["9.28", "11.72"]);
    expect((107 - west) * 111.32 * Math.cos((11 * Math.PI) / 180)).toBeCloseTo(80, 5);
    expect(east - 108).toBeCloseTo(107 - west, 5);
  });

  it("grows and shrinks with the trip, and is missing without places", () => {
    const { map } = fakeMap();
    const near = tripArea(map, trip([10, 107]), none, size)!;
    const far = tripArea(map, trip([10, 107], [21, 105.8]), none, size)!;
    expect(isWithin(near, far)).toBe(true);
    expect(isWithin(far, near)).toBe(false);
    expect(tripArea(map, trip(), none, size)).toBeNull();
    expect(tripArea(map, parseTrip({ id: "t", request: {}, itinerary: { days: [{ activities: [{ title: "A" }] }] } }), none, size)).toBeNull();
  });

  it("leaves room for every view the page itself shows", () => {
    const { map } = fakeMap();
    // Zoomed out this far, 400 pixels are much more than the trip and 80 km.
    map.cameraForBounds = () => ({ center: { lng: 107, lat: 10 }, zoom: 5 });
    const [[west], [east]] = tripArea(map, trip([10, 106.9], [10, 107.1]), none, size)!;
    expect(east - west).toBeCloseTo((360 * 400) / (512 * 2 ** 5), 5);
  });
});

it("knows when a pin is out of sight", () => {
  const size = { width: 390, height: 300 };
  expect(isSeen({ x: 100, y: 200 }, size)).toBe(true);
  expect(isSeen({ x: -5, y: 200 }, size)).toBe(false);
  expect(isSeen({ x: 100, y: 330 }, size)).toBe(false);
  expect(isSeen({ x: 100, y: 5 }, size)).toBe(false);
});

it("goes back to the pins, at once for reduced motion", () => {
  const { map, calls } = fakeMap();
  const padding = { top: 0, bottom: 0, left: 0, right: 0 };
  returnTo(map, to, padding, false);
  returnTo(map, to, padding, true);
  returnTo(map, [], padding, false);
  expect(calls.map(([name]) => name)).toEqual(["easeTo", "jumpTo"]);
});
