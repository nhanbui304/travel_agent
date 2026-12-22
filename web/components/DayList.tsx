"use client";

import { useDroppable } from "@dnd-kit/core";
import { SortableContext } from "@dnd-kit/sortable";
import type { ReactNode } from "react";
import {
  dayColor,
  formatDayDate,
  formatKm,
  formatRating,
  type Activity,
  type Day,
  type DaySelection,
  type Trip,
} from "@/lib/trip";
import { formatWeather, type DayWeather } from "@/lib/weather";
import StopRow from "./StopRow";

type Props = {
  trip: Trip;
  selected: DaySelection;
  activeKey: string | null;
  busy: boolean;
  readOnly: boolean;
  /** Forecast by day number, for the days that have one. */
  weather?: Record<number, DayWeather>;
  onToggle: (key: string) => void;
  /** What drops down under the open stop. */
  renderPanel: (activity: Activity, day: Day) => ReactNode;
  /** The add button or form at the end of a day. */
  renderEnd: (day: Day) => ReactNode;
};

function DayEnd({ day, children }: { day: Day; children: ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id: `end-${day.day_number}` });
  return (
    <div ref={setNodeRef} className={isOver ? "day-end drop-before" : "day-end"}>
      {children}
    </div>
  );
}

// The rows stay still while dragging; a line shows where the stop will land.
const still = () => null;

export default function DayList({ trip, selected, activeKey, busy, readOnly, weather = {}, onToggle, renderPanel, renderEnd }: Props) {
  return (
    <>
      {trip.days.map((day, dayIndex) => {
        if (selected !== "all" && day.day_number !== selected) return null;
        const date = formatDayDate(trip.startDate, day.day_number);
        return (
          <section
            key={day.day_number}
            className="day"
            style={{ "--day": dayColor(dayIndex) } as React.CSSProperties}
          >
            <h2>
              Ngày {day.day_number}
              {day.title && `: ${day.title}`}
            </h2>
            {date && (
              <p className="day-date">
                {date}
                {weather[day.day_number] && <span>{formatWeather(weather[day.day_number])}</span>}
              </p>
            )}
            {day.warnings.map((warning) => (
              <p key={warning} className="day-warning">
                {warning}
              </p>
            ))}
            {day.activities.length === 0 && <p className="day-empty">Ngày này chưa có hoạt động.</p>}
            <SortableContext items={day.activities.map((activity) => activity.id)} strategy={still}>
              <ol>
                {day.activities.map((activity, index) => {
                  const open = activeKey === activity.id;
                  const leg = index < day.activities.length - 1 ? day.legs[index] : null;
                  return (
                    <li key={activity.id} className={open ? "is-open" : undefined}>
                      <StopRow
                        activity={activity}
                        order={index + 1}
                        open={open}
                        disabled={busy}
                        readOnly={readOnly}
                        onToggle={() => onToggle(activity.id)}
                      />
                      {open && renderPanel(activity, day)}
                      {leg && (
                        <p className="leg">
                          {leg[0]} phút, {formatKm(leg[1])}
                        </p>
                      )}
                    </li>
                  );
                })}
              </ol>
            </SortableContext>
            <DayEnd day={day}>{renderEnd(day)}</DayEnd>
          </section>
        );
      })}
      {trip.days.length === 0 && <p className="day-empty">Chuyến đi này chưa có ngày nào.</p>}
      {Object.keys(weather).length > 0 && (
        <p className="weather-source">
          Dự báo thời tiết của{" "}
          <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">
            Open-Meteo
          </a>
        </p>
      )}
      {trip.options.length > 0 && (
        <details className="options">
          <summary>Địa điểm khác có thể ghé ({trip.options.length})</summary>
          <ul>
            {trip.options.map((option, index) => (
              <li key={`${option.name}-${index}`}>
                {option.name}
                {option.rating !== undefined && (
                  <span> ★ {formatRating(option.rating, option.reviews)}</span>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}
