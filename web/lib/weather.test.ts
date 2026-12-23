import { afterEach, expect, it, vi } from "vitest";
import { fileName } from "./plan";
import type { Trip } from "./trip";
import { forecastSpots, formatWeather, loadForecast, skyOf } from "./weather";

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

it("formats the forecast and the file name", () => {
  expect(formatWeather({ min: 24, max: 32, rain: 40 })).toBe("24–32°C, khả năng mưa 40%");
  expect(formatWeather({ min: 24, max: 32, rain: null })).toBe("24–32°C");
  expect([fileName("Vũng Tàu"), fileName("Đà Lạt"), fileName("  ")]).toEqual(["vung-tau", "da-lat", "chuyen-di"]);
});

it("turns the weather codes into a sky", () => {
  expect([0, 2, 3, 45, 61, 73, 81, 86, 95, null].map(skyOf)).toEqual(["sun", "fair", "cloud", "fog", "rain", "snow", "rain", "snow", "storm", undefined]);
});
