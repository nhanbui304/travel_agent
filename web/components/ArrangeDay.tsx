"use client";

import { useState } from "react";
import type { EditOp } from "@/lib/edit";
import { arrangeDay, type Arrangement } from "@/lib/plan";
import type { TripData } from "@/lib/trip";

type Props = { data: TripData; day: number; busy: boolean; onEdit: (op: EditOp) => Promise<boolean> };
type Found = { data: TripData; arrangement: Arrangement | null } | { data: TripData; problem: string };

/** Looks for a shorter way round a day and shows it before anything changes. */
export default function ArrangeDay({ data, day, busy, onEdit }: Props) {
  const [found, setFound] = useState<Found | null>(null);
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
          const answer = await arrangeDay(data, day);
          setFound(answer.ok ? { data, ...answer.body } : { data, problem: answer.message });
          setLooking(false);
        }}
      >
        {looking ? "Đang tìm…" : "Sắp lại ngày"}
      </button>
    );
  }
  const close = (label: string) => (
    <button type="button" className="quiet" onClick={() => setFound(null)}>
      {label}
    </button>
  );
  if ("problem" in found || !found.arrangement) {
    return (
      <div className="arrange" role="status">
        <p>
          {"problem" in found
            ? found.problem
            : "Thứ tự hiện tại đã gọn. Bữa ăn và điểm khóa giờ giữ nguyên chỗ, nên đổi các điểm còn lại không đi nhanh hơn."}
        </p>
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
      <ol>
        {arrangement.stops.map((stop) => (
          <li key={stop.id}>
            <span>{stop.start_time ?? "--:--"}</span> {stop.title}
          </li>
        ))}
      </ol>
      <p className="place-muted">Bữa ăn và điểm khóa giờ giữ nguyên chỗ.</p>
      <div className="form-actions">
        <button
          type="button"
          className="solid"
          disabled={busy}
          onClick={() => onEdit({ type: "arrange", day, order: arrangement.order })}
        >
          Đổi theo thứ tự này
        </button>
        {close("Giữ nguyên")}
      </div>
    </div>
  );
}
