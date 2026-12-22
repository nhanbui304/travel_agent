"use client";

import { useState } from "react";
import { changedFields, fieldsOf, type Changes } from "@/lib/edit";
import type { Activity } from "@/lib/trip";

type Props = {
  activity: Activity;
  currency: string;
  busy: boolean;
  onSave: (changes: Changes) => void;
  onCancel: () => void;
};

export default function StopForm({ activity, currency, busy, onSave, onCancel }: Props) {
  // Compared with what the form opened with, so a change someone else saves meanwhile is kept.
  const [opened] = useState(activity);
  const [fields, setFields] = useState(() => fieldsOf(activity));
  const text = (name: "title" | "start" | "stay" | "priceMin" | "priceMax" | "note") => ({
    value: fields[name],
    onChange: (event: { target: { value: string } }) =>
      setFields((current) => ({ ...current, [name]: event.target.value })),
  });
  const unit = currency === "VND" ? "đ" : currency;
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault();
        onSave(changedFields(opened, fields));
      }}
    >
      <label className="wide">
        Tên
        <input required maxLength={200} {...text("title")} />
      </label>
      <label>
        Bắt đầu
        <input type="time" required={Boolean(activity.start_time)} {...text("start")} />
      </label>
      <label>
        Ở lại (phút)
        <input type="number" inputMode="numeric" required min={5} max={720} {...text("stay")} />
      </label>
      <label>
        Giá từ ({unit})
        <input type="number" inputMode="numeric" min={0} max={10000000} {...text("priceMin")} />
      </label>
      <label>
        Giá đến ({unit})
        <input type="number" inputMode="numeric" min={0} max={10000000} {...text("priceMax")} />
      </label>
      <label className="wide">
        Ghi chú
        <textarea rows={2} maxLength={1000} {...text("note")} />
      </label>
      <label className="check wide">
        <input
          type="checkbox"
          checked={fields.locked}
          onChange={(event) => setFields((current) => ({ ...current, locked: event.target.checked }))}
        />
        Khóa giờ, không tự dời khi sửa điểm khác
      </label>
      <div className="form-actions wide">
        <button type="submit" className="solid" disabled={busy}>
          Lưu
        </button>
        <button type="button" className="quiet" onClick={onCancel}>
          Hủy
        </button>
      </div>
    </form>
  );
}
