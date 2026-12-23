"use client";

import "@/app/weather.css";
import { useState } from "react";
import { dayColor, formatDayDate, type DaySelection, type Trip } from "@/lib/trip";
import { isPhone } from "@/lib/useSheet";
import { formatWeather, SKY, type DayWeather, type Sky } from "@/lib/weather";
import { SkyIcon } from "./icons";

const SHORT: Record<string, string> = { "Chủ Nhật": "CN", "Thứ Hai": "T2", "Thứ Ba": "T3", "Thứ Tư": "T4", "Thứ Năm": "T5", "Thứ Sáu": "T6", "Thứ Bảy": "T7" };
const KEY = "trip-weather";

const skyFor = ({ sky, rain }: DayWeather): Sky => sky ?? ((rain ?? 0) >= 50 ? "rain" : "fair");

function openAtFirst(): boolean {
  if (isPhone()) return false;
  try {
    return localStorage.getItem(KEY) !== "closed";
  } catch {
    return true;
  }
}

type Props = { trip: Trip; weather: Record<number, DayWeather>; selected: DaySelection; onSelect: (day: number) => void };

/** The forecast on the map: a column for the chance of rain on each day. Folded, only that of one day. */
export default function WeatherPanel({ trip, weather, selected, onSelect }: Props) {
  const [open, setOpen] = useState(openAtFirst);
  const days = trip.days.flatMap((day, index) => {
    const found = weather[day.day_number];
    const [weekday, date] = formatDayDate(trip.startDate, day.day_number)?.split(", ") ?? [];
    return found ? [{ number: day.day_number, index, found, weekday, date }] : [];
  });
  if (!days.length) return null;
  const now = days.find(({ number }) => number === selected) ?? days[0];

  const toggle = () => {
    setOpen(!open);
    if (isPhone()) return;
    try {
      localStorage.setItem(KEY, open ? "closed" : "open");
    } catch {
      // Then it opens again on the next visit.
    }
  };

  return (
    <section className={open ? "weather is-open" : "weather"} aria-label="Thời tiết">
      <button type="button" className="weather-head" aria-expanded={open} title={open ? "Thu gọn" : "Xem cả chuyến"} onClick={toggle}>
        {open ? (
          <>
            <b>Thời tiết</b>
            <span>khả năng mưa lúc cao nhất</span>
          </>
        ) : (
          <>
            <SkyIcon sky={skyFor(now.found)} />
            <b>
              {now.found.min}–{now.found.max}°
            </b>
            <span>{now.found.rain === null ? `ngày ${now.number}` : `mưa ${now.found.rain}%`}</span>
          </>
        )}
        <svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="2">
          <path d={open ? "M2 4l4 4 4-4" : "M2 8l4-4 4 4"} />
        </svg>
      </button>
      {open && (
        <ol>
          {days.map(({ number, index, found, weekday, date }) => (
            <li key={number}>
              <button
                type="button"
                aria-pressed={selected === number}
                aria-label={`Ngày ${number}, ${weekday} ${date}: ${SKY[skyFor(found)]}, ${formatWeather(found)}`}
                title={`${SKY[skyFor(found)]}, ${formatWeather(found)}`}
                style={{ "--day": dayColor(index) } as React.CSSProperties}
                onClick={() => onSelect(number)}
              >
                <span className="weather-day">
                  {weekday && (SHORT[weekday] ?? weekday)} <small>{date}</small>
                </span>
                <SkyIcon sky={skyFor(found)} />
                <span className="weather-heat">
                  {found.max}° <small>{found.min}°</small>
                </span>
                <span className="weather-bar">
                  <span style={{ height: `${found.rain ?? 0}%` }} />
                </span>
                <b>{found.rain === null ? "?" : `${found.rain}%`}</b>
              </button>
            </li>
          ))}
        </ol>
      )}
      {open && (now.found.wet || now.found.rain !== null) && (
        <p className="weather-note">
          <b>Ngày {now.number}:</b> {now.found.wet ?? "ít khả năng mưa"}
        </p>
      )}
    </section>
  );
}
