"use client";

import { useDroppable } from "@dnd-kit/core";
import { SortableContext } from "@dnd-kit/sortable";
import type { ReactNode } from "react";
import { isOption } from "@/lib/dragPlaces";
import { legUrl, WALK_KM } from "@/lib/directions";
import type { EditOp } from "@/lib/edit";
import type { DayBookings, DayLine, Mark } from "@/lib/extras";
import {
  dayColor,
  dayPart,
  daySummary,
  formatDayDate,
  formatKm,
  indexByTime,
  placeName,
  type Activity,
  type Day,
  type DaySelection,
  type Leg as LegData,
  type Trip,
} from "@/lib/trip";
import { useFlash } from "@/lib/useFlash";
import { formatWeather, type DayWeather } from "@/lib/weather";
import { Icon, type Shape } from "./icons";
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
  /** The day of the trip that is today, where the way starts from where the phone is. */
  today?: number;
  readOnly: boolean;
  /** Forecast by day number, for the days that have one. */
  weather?: Record<number, DayWeather>;
  bookings?: { days: Record<number, DayBookings>; marks: Record<string, Mark[]> };
  onBooking?: (id: string) => void;
  onToggle: (key: string) => void;
  onHot?: (key: string | null) => void;
  onMove?: (op: Extract<EditOp, { type: "move" }>) => void;
  /** What an open stop shows. */
  renderPanel: (activity: Activity, day: Day) => ReactNode;
  /** The add button or form at the end of a day. */
  renderEnd: (day: Day) => ReactNode;
};

function DayEnd({ day, children }: { day: Day; children: ReactNode }) {
  const { setNodeRef, isOver, active } = useDroppable({ id: `end-${day.day_number}` });
  // A place from the right lands somewhere in the day, so the whole day is marked.
  const mark = active && isOption(active.id) ? " is-target" : " drop-before";
  return (
    <div ref={setNodeRef} className={`day-end${isOver ? mark : ""}`}>
      {children}
    </div>
  );
}

type LegProps = { leg: LegData | undefined; pending: boolean; transport?: string; from: Activity; to: Activity; today: boolean };

function Leg({ leg, pending, transport, from, to, today }: LegProps) {
  const ref = useFlash<HTMLElement>(leg?.[1]);
  if (pending) return <p className="leg">Đang tính đường đi…</p>;
  if (!leg) return <p className="leg">Chưa tính được đường đi</p>;
  const [minutes, km] = leg;
  const url = legUrl(from, to, transport, km, today);
  const way = url && (
    <a href={url} target="_blank" rel="noreferrer" aria-label={`Chỉ đường tới ${placeName(to)}`}>
      Chỉ đường
    </a>
  );
  if (transport === "transit") {
    return (
      <p className="leg">
        <b ref={ref}>{formatKm(km)}</b>{" "}
        <span>
          {km <= WALK_KM ? "Đi bộ" : "Metro, xe buýt"}, khoảng {Math.max(1, Math.round(minutes))} phút
        </span>{" "}
        {way}
      </p>
    );
  }
  return (
    <p className="leg">
      <b ref={ref}>{formatKm(km)}</b>, {minutes < 1 ? "chưa tới 1" : Math.round(minutes)} phút{way && <> {way}</>}
    </p>
  );
}

/** Bookings between the stops. They are no points on the way, so they have no number. */
function BookedLines({ lines = [], onOpen }: { lines?: DayLine[]; onOpen?: (id: string) => void }) {
  return lines.map(({ item, time, text }) => (
    <button key={`${item.id} ${text}`} type="button" className={`day-line${item.pending ? " is-pending" : ""}`} onClick={() => onOpen?.(item.id)}>
      <Icon of={item.kind as Shape} />
      {time && <time>{time}</time>}
      <span>
        {text}
        {item.pending && <small> (chưa đặt)</small>}
      </span>
    </button>
  ));
}

// The rows stay still while dragging; a line shows where the stop will land.
const still = () => null;

export default function DayList(props: Props) {
  const { trip, selected, activeKey, hotKey, busy, pending = false, today, readOnly, weather = {}, bookings, onBooking } = props;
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
        const booked = bookings?.days[day.day_number];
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
            {booked && booked.top.length > 0 && (
              <div className="day-top">
                <BookedLines lines={booked.top} onOpen={onBooking} />
              </div>
            )}
            {day.activities.length === 0 && (booked?.before[""]?.length ?? 0) > 0 && (
              <div className="day-top">
                <BookedLines lines={booked?.before[""]} onOpen={onBooking} />
              </div>
            )}
            {day.activities.length === 0 && (
              <p className={readOnly ? "day-empty" : "day-empty is-open"}>
                {readOnly ? "Ngày này chưa có điểm nào." : "Đường còn trống. Thêm nơi bạn muốn đi, thứ tự và giờ sửa sau cũng được."}
              </p>
            )}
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
                        <BookedLines lines={booked?.before[activity.id]} onOpen={onBooking} />
                        {part !== before && <p className="day-part">{part}</p>}
                        <StopRow
                          activity={activity}
                          order={index + 1}
                          money={trip.money}
                          open={open}
                          hot={(hotKey ?? activeKey) === activity.id}
                          disabled={busy}
                          readOnly={readOnly}
                          offMap={mapped && activity.lat === undefined}
                          moves={movesOf(activity, day, index)}
                          marks={bookings?.marks[activity.id]}
                          onBooking={onBooking}
                          onToggle={() => onToggle(activity.id)}
                          onHot={(hot) => onHot?.(hot ? activity.id : null)}
                        >
                          {open && renderPanel(activity, day)}
                        </StopRow>
                        {index < day.activities.length - 1 && (leg || mapped) && (
                          <Leg
                            leg={leg}
                            pending={pending}
                            transport={trip.transport}
                            from={activity}
                            to={day.activities[index + 1]}
                            today={day.day_number === today}
                          />
                        )}
                      </li>
                    );
                  })}
                  {booked?.before[""] && (
                    <li>
                      <BookedLines lines={booked.before[""]} onOpen={onBooking} />
                    </li>
                  )}
                </ol>
              )}
            </SortableContext>
            <DayEnd day={day}>{renderEnd(day)}</DayEnd>
          </section>
        );
      })}
      {trip.days.length === 0 && <p className="day-empty">Chuyến đi này chưa có ngày nào.</p>}
      {trip.days.some((day) => day.activities.some((stop) => stop.price_max)) && (
        <p className="weather-source">Giá trong lịch là ước tính, giá tại chỗ có thể khác.</p>
      )}
      {trip.money.currency !== "VND" && trip.money.rate !== undefined && (
        <p className="weather-source">
          Quy đổi theo tỷ giá{trip.money.rateDate && ` ngày ${trip.money.rateDate.split("-").reverse().join("/")}`} của{" "}
          <a href="https://www.exchangerate-api.com" target="_blank" rel="noreferrer">
            Exchange Rate API
          </a>
        </p>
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
