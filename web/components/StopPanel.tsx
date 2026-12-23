"use client";

import { useState } from "react";
import { chosenPlace, type EditOp } from "@/lib/edit";
import { extraDescription, placeName, type Activity } from "@/lib/trip";
import Heart from "./Heart";
import PlaceDetails from "./PlaceDetails";
import PlacePicker from "./PlacePicker";
import StopForm from "./StopForm";

type Props = {
  activity: Activity;
  city: string;
  currency: string;
  busy: boolean;
  readOnly: boolean;
  /** Show only what is already known about places. */
  savedOnly?: boolean;
  onEdit: (op: EditOp) => Promise<boolean>;
  /** Writes down a table or ticket for this stop. */
  onBook?: () => void;
};

export default function StopPanel({ activity, city, currency, busy, readOnly, savedOnly, onEdit, onBook }: Props) {
  const [chosen, setMode] = useState<"view" | "edit" | "replace">("view");
  const mode = readOnly ? "view" : chosen;
  const { id } = activity;
  const description = extraDescription(activity);
  const finish = async (op: EditOp) => {
    if (await onEdit(op)) setMode("view");
  };
  return (
    <div className="panel">
      {description && <p>{description}</p>}
      {mode === "edit" && (
        <StopForm
          activity={activity}
          currency={currency}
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
            label={`Đổi ${placeName(activity)} thành`}
            busy={busy}
            onChoose={(place) => finish({ type: "replace", id, ...chosenPlace(place) })}
            onCancel={() => setMode("view")}
          />
          <button type="button" className="quiet" onClick={() => setMode("view")}>
            Hủy
          </button>
        </>
      )}
      {mode === "view" && readOnly && activity.place_id && (
        <div className="panel-actions">
          <Heart place={{ ...activity, name: placeName(activity) }} words />
        </div>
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
          {/* A meal is never dropped anyway. */}
          {!activity.is_meal && (
            <button
              type="button"
              className="quiet"
              aria-pressed={Boolean(activity.must)}
              title="Khi trễ giờ, app không bỏ điểm này"
              disabled={busy}
              onClick={() => onEdit({ type: "update", id, must: !activity.must })}
            >
              {activity.must ? "Bỏ dấu phải đi" : "Phải đi"}
            </button>
          )}
          <Heart place={{ ...activity, name: placeName(activity) }} words />
          {onBook && (
            <button type="button" className="quiet" onClick={onBook}>
              Ghi đặt chỗ
            </button>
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
      {mode === "view" && <PlaceDetails key={activity.place_id ?? id} activity={activity} city={city} savedOnly={savedOnly} />}
    </div>
  );
}
