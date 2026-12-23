import { useEffect, useRef, useState } from "react";
import type { Trip } from "./trip";

export type Sky = "sun" | "fair" | "cloud" | "fog" | "rain" | "storm" | "snow";
export type DayWeather = { min: number; max: number; rain: number | null; sky?: Sky };
type Spot = { day: number; date: string; lat: number; lon: number };

const FORECAST_DAYS = 16;

const addDays = (date: string, days: number) => {
  const day = new Date(`${date}T00:00:00Z`);
  if (Number.isNaN(day.getTime())) return "";
  day.setUTCDate(day.getUTCDate() + days);
  return day.toISOString().slice(0, 10);
};
/** Of the codes of the World Meteorological Organization. */
export function skyOf(code: unknown): Sky | undefined {
  if (typeof code !== "number") return undefined;
  if (code <= 1) return "sun";
  if (code === 2) return "fair";
  if (code === 3) return "cloud";
  if (code <= 48) return "fog";
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return "snow";
  return code >= 95 ? "storm" : "rain";
}
export const SKY: Record<Sky, string> = {
  sun: "Trời nắng",
  fair: "Nắng nhẹ, có mây",
  cloud: "Nhiều mây",
  fog: "Có sương mù",
  rain: "Có mưa",
  storm: "Có dông",
  snow: "Có tuyết",
};
const middle = (values: number[]) => values.sort((a, b) => a - b)[Math.floor(values.length / 2)];

/** Where each day of the trip takes place, for the days that already have a forecast. */
export function forecastSpots(trip: Trip, today: string): Spot[] {
  if (!trip.startDate) return [];
  const last = addDays(today, FORECAST_DAYS - 1);
  const placed = trip.days.map((day) => day.activities.filter((stop) => stop.lat !== undefined && stop.lon !== undefined));
  return trip.days.flatMap((day, index) => {
    // A day without known places is most likely near the rest of the trip.
    const stops = placed[index].length ? placed[index] : placed.flat();
    const date = addDays(trip.startDate!, day.day_number - 1);
    if (!stops.length || !date || date < today || date > last) return [];
    // One decimal is about 10 km, so small edits do not ask again.
    const near = (values: number[]) => Math.round(middle(values) * 10) / 10;
    return [
      { day: day.day_number, date, lat: near(stops.map((s) => s.lat!)), lon: near(stops.map((s) => s.lon!)) },
    ];
  });
}

export async function loadForecast(spots: Spot[]): Promise<Record<number, DayWeather>> {
  const params = new URLSearchParams({
    latitude: spots.map((spot) => spot.lat).join(),
    longitude: spots.map((spot) => spot.lon).join(),
    daily: "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
    timezone: "auto",
    forecast_days: String(FORECAST_DAYS),
  });
  const response = await fetch(`https://api.open-meteo.com/v1/forecast?${params}`, {
    referrerPolicy: "no-referrer",
  });
  if (!response.ok) throw new Error("weather");
  const body = await response.json();
  // One place comes back as an object, several as a list.
  const places = Array.isArray(body) ? body : [body];
  const found: Record<number, DayWeather> = {};
  spots.forEach((spot, index) => {
    const daily = places[index]?.daily;
    const at = daily?.time?.indexOf(spot.date) ?? -1;
    const max = daily?.temperature_2m_max?.[at];
    const min = daily?.temperature_2m_min?.[at];
    if (typeof max !== "number" || typeof min !== "number") return;
    const rain = daily.precipitation_probability_max?.[at];
    found[spot.day] = { min: Math.round(min), max: Math.round(max), rain: typeof rain === "number" ? rain : null, sky: skyOf(daily.weather_code?.[at]) };
  });
  return found;
}

const localToday = () => {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
};

/** Forecast by day number. Empty without a forecast or when the service cannot be reached. */
export function useWeather(trip: Trip): Record<number, DayWeather> {
  const [found, setFound] = useState<Record<number, DayWeather>>({});
  const asked = useRef("[]");
  useEffect(() => {
    const spots = forecastSpots(trip, localToday());
    const wanted = JSON.stringify(spots);
    // Most edits change neither the dates nor the area.
    if (wanted === asked.current) return;
    asked.current = wanted;
    (spots.length ? loadForecast(spots) : Promise.resolve({})).then(
      (days) => asked.current === wanted && setFound(days),
      () => asked.current === wanted && setFound({}),
    );
  }, [trip]);
  return found;
}

export const formatWeather = ({ min, max, rain }: DayWeather) =>
  `${min}–${max}°C${rain === null ? "" : `, khả năng mưa ${rain}%`}`;
