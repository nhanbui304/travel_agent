"use client";

import { useDroppable } from "@dnd-kit/core";
import { SortableContext } from "@dnd-kit/sortable";
import type { ReactNode } from "react";
import type { EditOp } from "@/lib/edit";
import {
  dayColor,
  dayPart,
  daySummary,
  formatDayDate,
  formatKm,
  formatRating,
  indexByTime,
  type Activity,
  type Day,
  type DaySelection,
  type Leg as LegData,
  type Trip,
} from "@/lib/trip";
import { useFlash } from "@/lib/useFlash";
import { formatWeather, type DayWeather } from "@/lib/weather";
import { Star } from "./icons";
import type { MenuItem } from "./Menu";
import StopRow from "./StopRow";

type Props = {
  trip: Trip;
  selected: DaySelection;
  activeKey: string | null;
  /** The stop pointed at, here or on the map. */
  hotKey?: string | null;
  busy: boolean;
  /** The way between stops is being worked out again. */
  pending?: boolean;
  readOnly: boolean;
  /** Forecast by day number, for the days that have one. */
  weather?: Record<number, DayWeather>;
  onToggle: (key: string) => void;
  onHot?: (key: string | null) => void;
  onMove?: (op: Extract<EditOp, { type: "move" }>) => void;
  /** What an open stop shows. */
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

function Leg({ leg, pending }: { leg: LegData | undefined; pending: boolean }) {
  const ref = useFlash<HTMLElement>(leg?.[1]);
  if (pending) return <p className="leg">Đang tính đường đi…</p>;
  if (!leg) return <p className="leg">Chưa tính được đường đi</p>;
  return (
    <p className="leg">
      <b ref={ref}>{formatKm(leg[1])}</b>, {leg[0] < 1 ? "chưa tới 1" : Math.round(leg[0])} phút
    </p>
  );
}

// The rows stay still while dragging; a line shows where the stop will land.
const still = () => null;

export default function DayList(props: Props) {
  const { trip, selected, activeKey, hotKey, busy, pending = false, readOnly, weather = {} } = props;
  const { onToggle, onHot, onMove, renderPanel, renderEnd } = props;

  const movesOf = (activity: Activity, day: Day, index: number): MenuItem[] => {
    const to = (target: Day, at: number) => () =>
      onMove?.({ type: "move", id: activity.id, day: target.day_number, index: at });
    return [
      { label: "Dời lên", onSelect: to(day, index - 1), disabled: index === 0 },
      { label: "Dời xuống", onSelect: to(day, index + 1), disabled: index === day.activities.length - 1 },
      ...trip.days
        .filter((other) => other !== day)
        .map((other) => ({
          label: `Sang ngày ${other.day_number}`,
          onSelect: to(other, indexByTime(other, activity.start_time)),
        })),
    ];
  };

  return (
    <>
      {trip.days.map((day, dayIndex) => {
        if (selected !== "all" && day.day_number !== selected) return null;
        const date = formatDayDate(trip.startDate, day.day_number);
        const mapped = day.activities.some((activity) => activity.lat !== undefined);
        let part: string | undefined;
        return (
          <section
            key={day.day_number}
            className="day"
            style={{ "--day": dayColor(dayIndex) } as React.CSSProperties}
          >
            <h2>
              {(selected === "all" || !day.title) && `Ngày ${day.day_number}`}
              {selected === "all" && day.title && ": "}
              {day.title}
            </h2>
            <p className="day-sum">
              {[date, day.activities.length > 0 && daySummary(day)].filter(Boolean).join(", ")}
              {weather[day.day_number] && <span>{formatWeather(weather[day.day_number])}</span>}
            </p>
            {day.warnings.map((warning) => (
              <p key={warning} className="day-warning">
                {warning}
              </p>
            ))}
            {day.activities.length === 0 && <p className="day-empty">Ngày này chưa có điểm nào.</p>}
            <SortableContext items={day.activities.map((activity) => activity.id)} strategy={still}>
              {day.activities.length > 0 && (
                <ol className="road">
                  {day.activities.map((activity, index) => {
                    const open = activeKey === activity.id;
                    const leg = day.legs[index];
                    const before = part;
                    part = dayPart(activity.start_time) ?? part;
                    return (
                      <li key={activity.id}>
                        {part !== before && <p className="day-part">{part}</p>}
                        <StopRow
                          activity={activity}
                          order={index + 1}
                          open={open}
                          hot={(hotKey ?? activeKey) === activity.id}
                          disabled={busy}
                          readOnly={readOnly}
                          offMap={mapped && activity.lat === undefined}
                          moves={movesOf(activity, day, index)}
                          onToggle={() => onToggle(activity.id)}
                          onHot={(hot) => onHot?.(hot ? activity.id : null)}
                        >
                          {open && renderPanel(activity, day)}
                        </StopRow>
                        {index < day.activities.length - 1 && (leg || mapped) && <Leg leg={leg} pending={pending} />}
                      </li>
                    );
                  })}
                </ol>
              )}
            </SortableContext>
            <DayEnd day={day}>{renderEnd(day)}</DayEnd>
          </section>
        );
      })}
      {trip.days.length === 0 && <p className="day-empty">Chuyến đi này chưa có ngày nào.</p>}
      {trip.options.length > 0 && (
        <details className="options">
          <summary>Địa điểm khác có thể ghé ({trip.options.length})</summary>
          <ul>
            {trip.options.map((option, index) => (
              <li key={`${option.name}-${index}`}>
                {option.name}
                {option.rating !== undefined && (
                  <span>
                    <Star /> {formatRating(option.rating, option.reviews)}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
      {Object.keys(weather).length > 0 && (
        <p className="weather-source">
          Dự báo thời tiết của{" "}
          <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">
            Open-Meteo
          </a>
        </p>
      )}
    </>
  );
}
