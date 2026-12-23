"use client";

import { useState } from "react";
import type { EditOp } from "@/lib/edit";
import { arrival, lateOp, nextStop, planLate, type LatePlan } from "@/lib/late";
import { placeName, type Day, type TripData } from "@/lib/trip";

type Props = {
  data: TripData;
  day: Day;
  /** This day is today, so the clock says how late it is. */
  now?: boolean;
  /** Ids of booked stops, which wait for nobody. */
  booked: string[];
  busy: boolean;
  onEdit: (op: EditOp) => Promise<boolean>;
};
type Ask = { next: string; start: string; must: string[] };
type Found = { data: TripData; ask: Ask } & ({ plan: LatePlan } | { problem: string });

const BY = [
  { minutes: 30, label: "30 phút" },
  { minutes: 60, label: "1 giờ" },
  { minutes: 90, label: "1 giờ rưỡi" },
];

/** For a day that does not go by the clock: fits the rest in, and shows it before anything changes. */
export default function RunningLate({ data, day, now, booked, busy, onEdit }: Props) {
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState("");
  const [looking, setLooking] = useState(false);
  const [found, setFound] = useState<Found | null>(null);
  const names = new Map(day.activities.map((stop) => [stop.id, placeName(stop)]));

  const show = () => {
    setChosen(nextStop(day, now ? new Date() : null));
    setFound(null);
    setOpen(true);
  };
  const close = () => {
    setOpen(false);
    setFound(null);
  };
  const find = async (ask: Ask) => {
    setLooking(true);
    const answer = await planLate(data, { ...ask, day: day.day_number, keep: booked });
    setFound(answer.ok ? { data, ask, plan: answer.body } : { data, ask, problem: answer.message });
    setLooking(false);
  };

  if (!open) {
    const button = (
      <button type="button" className="quiet" disabled={busy} onClick={show}>
        Đang trễ
      </button>
    );
    return now ? (
      <div className="late-now">
        <p>Hôm nay là ngày {day.day_number}. Đi trễ hơn lịch?</p>
        {button}
      </div>
    ) : (
      button
    );
  }

  // What was found belongs to the trip as it was then.
  const plan = found && found.data === data && "plan" in found ? found.plan : null;
  if (!plan || !found) {
    // Somebody else can have taken the stop out meanwhile.
    const next = names.has(chosen) ? chosen : nextStop(day, null);
    return (
      <div className="arrange late" role="group" aria-label={`Đang trễ, ngày ${day.day_number}`}>
        <label>
          Bạn đang tới
          <select value={next} disabled={looking} onChange={(event) => setChosen(event.target.value)}>
            {day.activities
              .filter((stop) => stop.start_time)
              .map((stop) => (
                <option key={stop.id} value={stop.id}>
                  {stop.start_time} {names.get(stop.id)}
                </option>
              ))}
          </select>
        </label>
        <p>Trễ khoảng bao lâu?</p>
        <div className="late-by">
          {BY.map(({ minutes, label }) => (
            <button
              key={minutes}
              type="button"
              className="quiet"
              disabled={busy || looking}
              onClick={() => find({ next, start: arrival(day, next, minutes), must: [] })}
            >
              {label}
            </button>
          ))}
          {now && (
            <button
              type="button"
              className="quiet"
              disabled={busy || looking}
              onClick={() => find({ next, start: arrival(day, next, new Date()), must: [] })}
            >
              Giờ mới xuất phát
            </button>
          )}
        </div>
        <p role="status">{looking ? "Đang tính lại…" : found?.data === data && "problem" in found ? found.problem : ""}</p>
        <div className="form-actions">
          <button type="button" className="quiet" onClick={close}>
            Đóng
          </button>
        </div>
      </div>
    );
  }

  const { ask } = found;
  const { stops, dropped, problems, estimated } = plan;
  return (
    <div className="arrange late" role="status">
      <p>
        <strong>
          {dropped.length
            ? `Không đủ giờ cho tất cả, nên bớt ${dropped.length} điểm`
            : problems.length
              ? "Còn chỗ chưa kịp"
              : "Vẫn kịp đi hết"}
        </strong>
      </p>
      {dropped.map((stop) => (
        <div key={stop.id} className="late-drop">
          <p>
            <b>{names.get(stop.id)}</b>{" "}
            {stop.day ? `chuyển sang ngày ${stop.day}, lúc ${stop.start_time}` : "để ở Địa điểm khác, ngày sau chưa có chỗ hợp"}
          </p>
          <button
            type="button"
            className="quiet"
            aria-label={`Phải đi ${names.get(stop.id)}`}
            disabled={busy || looking}
            onClick={() => find({ ...ask, must: [...ask.must, stop.id] })}
          >
            Phải đi
          </button>
        </div>
      ))}
      {problems.length > 0 && (
        <ul className="late-problems">
          {problems.map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      )}
      <ol>
        {stops.map((stop) => (
          <li key={stop.id}>
            <span>{stop.start_time ?? "--:--"}</span> {names.get(stop.id)}
            {stop.stay_minutes !== stop.old_stay && (
              <em>
                {" "}
                (ở {stop.stay_minutes} phút, trước là {stop.old_stay})
              </em>
            )}
          </li>
        ))}
      </ol>
      <p className="place-muted">
        Bữa ăn, điểm khóa giờ và điểm đã đặt chỗ không bị bỏ.{estimated && " Đường đi là ước lượng theo khoảng cách."}
      </p>
      <div className="form-actions">
        <button type="button" className="solid" disabled={busy || looking} onClick={() => onEdit(lateOp(day.day_number, plan)).then((ok) => ok && close())}>
          Đổi theo giờ này
        </button>
        <button type="button" className="quiet" onClick={close}>
          Giữ nguyên
        </button>
      </div>
    </div>
  );
}
