"use client";

import { useState, type ReactNode } from "react";
import type { Answer } from "@/lib/api";
import type { EditOp } from "@/lib/edit";
import { arrangeDay, arrangeTrip } from "@/lib/plan";
import { parseTrip, type TripData } from "@/lib/trip";

type Props = { data: TripData; busy: boolean; onEdit: (op: EditOp) => Promise<boolean> };
type Shared = { saved_minutes: number; total_minutes: number; estimated: boolean };
type Found<T> = { data: TripData; arrangement: T | null } | { data: TripData; problem: string };

/** Looks for a shorter way round and shows it before anything changes. */
function Arrange<T extends Shared>({
  data,
  busy,
  onEdit,
  label,
  apply,
  none,
  kept,
  find,
  toOp,
  children,
}: Props & {
  label: string;
  apply: string;
  none: string;
  kept: string;
  find: () => Promise<Answer<{ arrangement: T | null }>>;
  toOp: (found: T) => EditOp;
  children: (found: T) => ReactNode;
}) {
  const [found, setFound] = useState<Found<T> | null>(null);
  const [looking, setLooking] = useState(false);

  // What was found belongs to the trip as it was then.
  if (!found || found.data !== data) {
    return (
      <button
        type="button"
        className="quiet"
        disabled={busy || looking}
        onClick={async () => {
          setLooking(true);
          const answer = await find();
          setFound(answer.ok ? { data, ...answer.body } : { data, problem: answer.message });
          setLooking(false);
        }}
      >
        {looking ? "Đang tìm…" : label}
      </button>
    );
  }
  const close = (text: string) => (
    <button type="button" className="quiet" onClick={() => setFound(null)}>
      {text}
    </button>
  );
  if ("problem" in found || !found.arrangement) {
    return (
      <div className="arrange" role="status">
        <p>{"problem" in found ? found.problem : none}</p>
        <div className="form-actions">{close("Đóng")}</div>
      </div>
    );
  }
  const { arrangement } = found;
  return (
    <div className="arrange" role="status">
      <p>
        <strong>Bớt {arrangement.saved_minutes} phút đi đường</strong>, còn {arrangement.total_minutes} phút
        {arrangement.estimated && " (ước lượng theo khoảng cách)"}
      </p>
      {children(arrangement)}
      <p className="place-muted">{kept}</p>
      <div className="form-actions">
        <button type="button" className="solid" disabled={busy} onClick={() => onEdit(toOp(arrangement))}>
          {apply}
        </button>
        {close("Giữ nguyên")}
      </div>
    </div>
  );
}

const clock = (time: string | null) => <span>{time ?? "--:--"}</span>;

export function ArrangeDay({ day, ...props }: Props & { day: number }) {
  return (
    <Arrange
      {...props}
      label="Sắp lại ngày"
      apply="Đổi theo thứ tự này"
      none="Thứ tự hiện tại đã gọn. Bữa ăn và điểm khóa giờ giữ nguyên chỗ, nên đổi các điểm còn lại không đi nhanh hơn."
      kept="Bữa ăn và điểm khóa giờ giữ nguyên chỗ."
      find={() => arrangeDay(props.data, day)}
      toOp={({ order }) => ({ type: "arrange", day, order })}
    >
      {({ stops }) => (
        <ol>
          {stops.map((stop) => (
            <li key={stop.id}>
              {clock(stop.start_time)} {stop.title}
            </li>
          ))}
        </ol>
      )}
    </Arrange>
  );
}

/** Near places on one day. `keep`: ids of stops that are booked. */
export function ArrangeTrip({ keep, ...props }: Props & { keep: string[] }) {
  const { days } = parseTrip(props.data);
  const dayOf = new Map(days.flatMap((day) => day.activities.map((stop) => [stop.id, day.day_number])));
  const isNew = (day: number, order: string[]) =>
    order.join() !== days.find((old) => old.day_number === day)?.activities.map((stop) => stop.id).join();

  return (
    <Arrange
      {...props}
      label="Sắp lại cả chuyến"
      apply="Đổi cả chuyến"
      none="Cả chuyến đã gọn, đổi chỗ các điểm không đi nhanh hơn đáng kể."
      kept="Giờ ăn giữ nguyên. Điểm khóa giờ và điểm đã đặt chỗ không bị dời."
      find={() => arrangeTrip(props.data, keep)}
      toOp={({ order }) => ({ type: "arrange_trip", days: order })}
    >
      {({ order, saved_km, days: planned }) => (
        <>
          {saved_km > 0 && <p>Đường ngắn hơn {saved_km.toLocaleString("vi-VN")} km.</p>}
          {planned
            .filter(({ day }, index) => isNew(day, order[index]))
            .map(({ day, title, stops }) => (
              <section key={day}>
                <h3>
                  Ngày {day}
                  {title && `: ${title}`}
                </h3>
                <ol>
                  {stops.map((stop) => (
                    <li key={stop.id}>
                      {clock(stop.start_time)} {stop.title}
                      {dayOf.get(stop.id) !== day && <em> (từ ngày {dayOf.get(stop.id)})</em>}
                    </li>
                  ))}
                </ol>
              </section>
            ))}
        </>
      )}
    </Arrange>
  );
}
