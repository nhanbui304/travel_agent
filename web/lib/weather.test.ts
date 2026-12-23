import { afterEach, expect, it, vi } from "vitest";
import { fileName } from "./plan";
import type { Trip } from "./trip";
import { forecastSpots, formatWeather, loadForecast, rainOf, skyOf } from "./weather";

const day = (day_number: number, ...points: [number, number][]) => ({
  day_number, title: "", legs: [], warnings: [],
  activities: points.map(([lat, lon], i) => ({ id: `${day_number}${i}`, title: "x", lat, lon })),
});
const trip = (startDate: string | undefined, ...days: ReturnType<typeof day>[]): Trip => ({
  id: "t", destination: "", startDate, money: { currency: "VND" }, days, options: [],
});

afterEach(() => vi.unstubAllGlobals());

it("asks only for days that already have a forecast", () => {
  const days = [day(1, [10.31, 107.04]), day(2, [16.06, 108.21])];
  const dates = (start?: string) => forecastSpots(trip(start, ...days), "2026-12-22").map((spot) => spot.date);
  expect(dates("2026-12-21")).toEqual(["2026-12-22"]);
  expect(dates("2027-01-06")).toEqual(["2027-01-06"]);
  expect(dates("2027-03-01")).toEqual([]);
  expect(dates(undefined)).toEqual([]);
  expect(dates("soon")).toEqual([]);
});

it("uses the area of each day, and that of the trip for a day without places", () => {
  const spots = forecastSpots(trip("2026-12-22", day(1, [10.31, 107.04], [10.36, 107.08], [21, 105]), day(2)), "2026-12-22");
  expect(spots.map(({ lat, lon }) => [lat, lon])).toEqual([[10.4, 107], [10.4, 107]]);
});

it("reads one place or several, and leaves out days without numbers", async () => {
  const daily = {
    time: ["2026-12-22", "2026-12-23"],
    temperature_2m_max: [31.6, null], temperature_2m_min: [24.4, null], precipitation_probability_max: [null, 5],
  };
  const spot = (d: number, date: string) => ({ day: d, date, lat: 10, lon: 107 });
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ daily }))));
  expect(await loadForecast([spot(1, "2026-12-22")])).toEqual({ 1: { min: 24, max: 32, rain: null } });
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify([{ daily }, { daily }]))));
  expect(await loadForecast([spot(1, "2026-12-22"), spot(2, "2026-12-23")])).toEqual({ 1: { min: 24, max: 32, rain: null } });
});

it("takes the hours of the day that was asked for", async () => {
  const time = ["2026-12-22", "2026-12-23"].flatMap((date) => hours().map(({ hour }) => `${date}T${String(hour).padStart(2, "0")}:00`));
  const body = {
    daily: {
      time: ["2026-12-22", "2026-12-23"], temperature_2m_max: [32, 32], temperature_2m_min: [24, 24],
      precipitation_probability_max: [90, 90], precipitation_sum: [0, 9], weather_code: [3, 80],
    },
    hourly: { time, precipitation: time.map((at) => (at === "2026-12-23T15:00" ? 9 : 0)), weather_code: time.map(() => 1) },
  };
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body))));
  const found = await loadForecast([{ day: 1, date: "2026-12-22", lat: 10, lon: 107 }]);
  expect(found[1]).toMatchObject({ sky: "sun", wet: "có thể lất phất" });
  expect((await loadForecast([{ day: 1, date: "2026-12-23", lat: 10, lon: 107 }]))[1]).toMatchObject({ sky: "rain", wet: "mưa vừa, buổi chiều" });
});

it("formats the forecast and the file name", () => {
  expect(formatWeather({ min: 24, max: 32, rain: 40 })).toBe("24–32°C, khả năng mưa 40%");
  expect(formatWeather({ min: 24, max: 32, rain: null })).toBe("24–32°C");
  expect(formatWeather({ min: 24, max: 32, rain: 92, wet: "mưa vừa, buổi chiều" })).toBe("24–32°C, khả năng mưa 92%: mưa vừa, buổi chiều");
  expect([fileName("Vũng Tàu"), fileName("Đà Lạt"), fileName("  ")]).toEqual(["vung-tau", "da-lat", "chuyen-di"]);
});

const hours = (wet: Record<number, number> = {}, dry = 2) =>
  Array.from({ length: 24 }, (_, hour) => ({ hour, mm: wet[hour] ?? 0, code: wet[hour] ? 61 : dry }));

it("draws rain only where it is likely and more than a few drops", () => {
  // Saigon, 24 December 2026: 0,3 mm in the whole day, and the worst hour has the code of drizzle.
  expect(rainOf({ rain: 22, mm: 0.3, code: 51, hours: hours({ 12: 0.1, 17: 0.1, 23: 0.1 }) })).toEqual({ sky: "fair", wet: undefined });
  // Vũng Tàu, 26 December 2026: likely, but next to nothing.
  expect(rainOf({ rain: 80, mm: 0, code: 3, hours: hours({}, 3) })).toEqual({ sky: "cloud", wet: "có thể lất phất" });
  expect(rainOf({ rain: 29, mm: 4.6, code: 53, hours: hours(Object.fromEntries(hours().map(({ hour }) => [hour, 0.2]))) })).toEqual({ sky: "cloud", wet: undefined });
  expect(rainOf({ rain: 92, mm: 13.8, code: 81, hours: hours({ 16: 0.5, 17: 3.5, 18: 4.8, 19: 4.9, 20: 0.1 }) })).toEqual({ sky: "rain", wet: "mưa vừa, chiều và tối" });
});

it("says how much it rains and when", () => {
  const wet = (mm: number, at: Record<number, number>, code = 61) => rainOf({ rain: 90, mm, code, hours: hours(at) }).wet;
  expect(wet(3, { 8: 3 })).toBe("mưa nhỏ, buổi sáng");
  expect(wet(6, { 2: 6 })).toBe("mưa vừa, rạng sáng");
  expect(wet(60, { 3: 20, 9: 20, 15: 20 })).toBe("mưa to, rải rác cả ngày");
  expect(wet(8, { 20: 8 }, 95)).toBe("mưa dông, buổi tối");
  expect(wet(8, { 9: 8 }, 73)).toBe("có tuyết, buổi sáng");
});

it("goes by the chance and the code when there is nothing by the hour", () => {
  expect(rainOf({ rain: 70, code: 61, hours: [] })).toEqual({ sky: "rain", wet: undefined });
  expect(rainOf({ rain: 10, code: 51, hours: [] })).toEqual({ sky: "cloud", wet: undefined });
  expect(rainOf({ rain: null, code: 0, hours: [] })).toEqual({ sky: "sun", wet: undefined });
  expect(rainOf({ rain: null, hours: [] })).toEqual({ sky: undefined, wet: undefined });
});

it("turns the weather codes into a sky", () => {
  expect([0, 2, 3, 45, 61, 73, 81, 86, 95, null].map(skyOf)).toEqual(["sun", "fair", "cloud", "fog", "rain", "snow", "rain", "snow", "storm", undefined]);
});
