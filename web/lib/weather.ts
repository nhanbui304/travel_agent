import { useEffect, useRef, useState } from "react";
import type { Trip } from "./trip";

export type Sky = "sun" | "fair" | "cloud" | "fog" | "rain" | "storm" | "snow";
export type DayWeather = {
  min: number;
  max: number;
  /** The chance of rain in the hour when it is most likely. */
  rain: number | null;
  sky?: Sky;
  /** How much rain and when, where rain is likely. */
  wet?: string;
};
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

type Hour = { hour: number; mm: number; code?: number };
type DayRain = { rain: number | null; /** In the whole day. */ mm?: number; /** Of the worst hour of the day. */ code?: number; hours: Hour[] };

const PARTS: [name: string, alone: string, from: number, to: number][] = [
  ["rạng sáng", "rạng sáng", 0, 5],
  ["sáng", "buổi sáng", 5, 11],
  ["chiều", "buổi chiều", 11, 18],
  ["tối", "buổi tối", 18, 24],
];

function whenOf(hours: Hour[]): string | undefined {
  const all = hours.reduce((sum, { mm }) => sum + mm, 0);
  if (!all) return undefined;
  const parts = PARTS.filter(([, , from, to]) => {
    // What is given for an hour fell in the hour before it.
    const fell = hours.filter(({ hour }) => Math.max(0, hour - 1) >= from && Math.max(0, hour - 1) < to);
    return fell.reduce((sum, { mm }) => sum + mm, 0) >= all / 5;
  });
  if (parts.length > 2) return "rải rác cả ngày";
  return parts.length === 1 ? parts[0][1] : parts.map(([name]) => name).join(" và ");
}

/** The code of a day is that of its worst hour, so a few drops would make it a rainy day. This looks at how much there is as well. */
export function rainOf({ rain, mm, code, hours }: DayRain): Pick<DayWeather, "sky" | "wet"> {
  const worst = skyOf(code);
  const falls = worst === "rain" || worst === "storm" || worst === "snow";
  const likely = rain === null ? falls : rain >= 50;
  if (likely && (mm === undefined || mm >= 1)) {
    const sky = falls ? worst : "rain";
    if (mm === undefined) return { sky, wet: undefined };
    const much = sky === "storm" ? "mưa dông" : sky === "snow" ? "có tuyết" : mm < 5 ? "mưa nhỏ" : mm <= 50 ? "mưa vừa" : "mưa to";
    return { sky, wet: [much, whenOf(hours)].filter(Boolean).join(", ") };
  }
  const dry = hours.flatMap(({ hour, code: of }) => (hour >= 6 && hour < 18 && of !== undefined && of <= 48 ? [of] : []));
  const sky = dry.length ? skyOf(middle(dry)) : falls ? "cloud" : worst;
  return { sky, wet: likely ? "có thể lất phất" : undefined };
}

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
    daily: "temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,weather_code",
    hourly: "precipitation,weather_code",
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
    const { daily, hourly } = places[index] ?? {};
    const at = daily?.time?.indexOf(spot.date) ?? -1;
    const max = daily?.temperature_2m_max?.[at];
    const min = daily?.temperature_2m_min?.[at];
    if (typeof max !== "number" || typeof min !== "number") return;
    const number = (value: unknown) => (typeof value === "number" ? value : undefined);
    const rain = number(daily.precipitation_probability_max?.[at]) ?? null;
    const hours = ((hourly?.time ?? []) as string[]).flatMap((time, i) =>
      time.startsWith(spot.date) ? [{ hour: Number(time.slice(11, 13)), mm: number(hourly.precipitation?.[i]) ?? 0, code: number(hourly.weather_code?.[i]) }] : [],
    );
    found[spot.day] = {
      min: Math.round(min),
      max: Math.round(max),
      rain,
      ...rainOf({ rain, mm: number(daily.precipitation_sum?.[at]), code: number(daily.weather_code?.[at]), hours }),
    };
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

export const formatWeather = ({ min, max, rain, wet }: DayWeather) =>
  [`${min}–${max}°C`, rain !== null && `, khả năng mưa ${rain}%`, wet && `${rain === null ? "," : ":"} ${wet}`].filter(Boolean).join("");
