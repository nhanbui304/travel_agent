"use client";

import { useState } from "react";
import { chosenPlace, type EditOp } from "@/lib/edit";
import type { Day } from "@/lib/trip";
import PlacePicker from "./PlacePicker";
import type { Point } from "./TripMap";

type Props = {
  city: string;
  day: Day;
  busy: boolean;
  picking: boolean;
  point: Point | null;
  onPicking: (on: boolean) => void;
  onAdd: (op: EditOp) => void;
  onCancel: () => void;
  onAsk?: (name: string) => void;
};

/** Add a saved place, or one of the traveller's own that Google does not know. */
export default function AddStop({ city, day, busy, picking, point, onPicking, onAdd, onCancel, onAsk }: Props) {
  const [custom, setCustom] = useState(false);
  const [title, setTitle] = useState("");
  const [start, setStart] = useState("");
  const base = { type: "add", day: day.day_number, index: day.activities.length } as const;
  return (
    <div className="add">
      {custom ? (
        <form
          className="form"
          onSubmit={(event) => {
            event.preventDefault();
            onAdd({ ...base, title: title.trim(), ...(start && { start_time: start }), ...point });
          }}
        >
          <label>
            Tên điểm
            <input
              autoFocus
              required
              pattern=".*\S.*"
              maxLength={200}
              value={title}
              onChange={(event) => setTitle(event.target.value)}
            />
          </label>
          <label>
            Bắt đầu (không bắt buộc)
            <input type="time" value={start} onChange={(event) => setStart(event.target.value)} />
          </label>
          <div className="wide">
            <button type="button" className="quiet" aria-pressed={picking} onClick={() => onPicking(!picking)}>
              {picking ? "Thôi chọn vị trí" : point ? "Chọn lại vị trí" : "Chọn vị trí trên bản đồ"}
            </button>
            <p className="place-muted">
              {point ? "Đã đặt vị trí trên bản đồ." : "Không có vị trí thì không tính được đường đi."}
            </p>
          </div>
          <div className="form-actions wide">
            <button type="submit" className="solid" disabled={busy}>
              Thêm vào ngày {day.day_number}
            </button>
            <button type="button" className="quiet" onClick={onCancel}>
              Hủy
            </button>
          </div>
        </form>
      ) : (
        <>
          <PlacePicker
            city={city}
            label={`Thêm vào ngày ${day.day_number}`}
            busy={busy}
            onChoose={(place) => onAdd({ ...base, ...chosenPlace(place) })}
            onCancel={onCancel}
            onAsk={onAsk}
          />
          <div className="form-actions">
            <button type="button" className="quiet" onClick={() => setCustom(true)}>
              Tự nhập điểm khác
            </button>
            <button type="button" className="quiet" onClick={onCancel}>
              Hủy
            </button>
          </div>
        </>
      )}
    </div>
  );
}
