"use client";

import { useEffect, useRef, useState } from "react";
import { formatDayDate, type PlaceOption, type Trip } from "@/lib/trip";

type Props = {
  option: PlaceOption;
  trip: Trip;
  /** The day it was dropped on, or the one being looked at. */
  day: number;
  onAdd: (day: number, automatic: boolean) => void;
  onClose: () => void;
};

/** Asks how a place from the right goes into the plan. */
export default function AddOption({ option, trip, day: first, onAdd, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [day, setDay] = useState(first);
  useEffect(() => dialog.current?.showModal(), []);
  const add = (automatic: boolean) => {
    dialog.current?.close();
    onAdd(day, automatic);
  };

  return (
    <dialog ref={dialog} className="share add-option" aria-labelledby="add-option-title" onClose={onClose}>
      <h2 id="add-option-title">Thêm {option.name}</h2>
      <p>App tự sắp giờ và lộ trình cho hợp nhé? Các điểm phía sau có thể lùi giờ.</p>
      <label>
        Vào ngày
        <select value={day} onChange={(event) => setDay(Number(event.target.value))}>
          {trip.days.map(({ day_number }) => (
            <option key={day_number} value={day_number}>
              {[`Ngày ${day_number}`, formatDayDate(trip.startDate, day_number)].filter(Boolean).join(", ")}
            </option>
          ))}
        </select>
      </label>
      <div className="form-actions">
        <button type="button" className="solid" onClick={() => add(true)}>
          Tự sắp cho hợp
        </button>
        <button type="button" className="quiet" onClick={() => add(false)}>
          Để cuối ngày, tôi tự kéo
        </button>
        <button type="button" className="link" onClick={() => dialog.current?.close()}>
          Hủy
        </button>
      </div>
    </dialog>
  );
}
