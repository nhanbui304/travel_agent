"use client";

import { useState } from "react";
import type { EditOp } from "@/lib/edit";
import type { Activity, Day } from "@/lib/trip";
import PlaceDetails from "./PlaceDetails";
import PlacePicker from "./PlacePicker";
import StopForm from "./StopForm";

type Props = {
  activity: Activity;
  day: Day;
  days: Day[];
  city: string;
  busy: boolean;
  readOnly: boolean;
  /** Show only what is already known about places. */
  savedOnly?: boolean;
  onEdit: (op: EditOp) => Promise<boolean>;
};

export default function StopPanel({ activity, day, days, city, busy, readOnly, savedOnly, onEdit }: Props) {
  const [chosen, setMode] = useState<"view" | "edit" | "replace">("view");
  const mode = readOnly ? "view" : chosen;
  const { id } = activity;
  const finish = async (op: EditOp) => {
    if (await onEdit(op)) setMode("view");
  };
  return (
    <div className="panel">
      {mode === "edit" && (
        <StopForm
          activity={activity}
          busy={busy}
          onSave={(changes) =>
            Object.keys(changes).length ? finish({ type: "update", id, ...changes }) : setMode("view")
          }
          onCancel={() => setMode("view")}
        />
      )}
      {mode === "replace" && (
        <>
          <PlacePicker
            city={city}
            label={`Đổi ${activity.title} thành`}
            busy={busy}
            onChoose={(place) => finish({ type: "replace", id, place_id: place.place_id })}
            onCancel={() => setMode("view")}
          />
          <button type="button" className="quiet" onClick={() => setMode("view")}>
            Hủy
          </button>
        </>
      )}
      {mode === "view" && !readOnly && (
        <div className="panel-actions">
          <button type="button" className="quiet" onClick={() => setMode("edit")}>
            Sửa
          </button>
          <button type="button" className="quiet" onClick={() => setMode("replace")}>
            Đổi chỗ khác
          </button>
          <button
            type="button"
            className="quiet"
            disabled={busy}
            onClick={() => onEdit({ type: "update", id, locked: !activity.locked })}
          >
            {activity.locked ? "Mở khóa giờ" : "Khóa giờ"}
          </button>
          {days.length > 1 && (
            <select
              aria-label="Chuyển sang ngày khác"
              value=""
              disabled={busy}
              onChange={(event) => {
                const target = days.find((other) => other.day_number === Number(event.target.value));
                if (target) {
                  onEdit({ type: "move", id, day: target.day_number, index: target.activities.length });
                }
              }}
            >
              <option value="">Chuyển sang ngày…</option>
              {days
                .filter((other) => other.day_number !== day.day_number)
                .map((other) => (
                  <option key={other.day_number} value={other.day_number}>
                    Ngày {other.day_number}
                  </option>
                ))}
            </select>
          )}
          <button
            type="button"
            className="quiet danger"
            disabled={busy}
            onClick={() => onEdit({ type: "remove", id })}
          >
            Bỏ khỏi lịch
          </button>
        </div>
      )}
      {mode === "view" && <PlaceDetails key={activity.place_id ?? id} activity={activity} savedOnly={savedOnly} />}
    </div>
  );
}
