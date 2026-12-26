"use client";

import Link from "next/link";
import { useState, type SubmitEvent } from "react";
import { quotaText, type CityChoice, type Quota } from "@/lib/jobs";
import type { Me } from "@/lib/supabase/session";
import { PACES, TRANSPORTS, type Pace, type TransportChoice, type TripDraft } from "@/lib/tripDraft";

export { forgetForm } from "@/lib/tripDraft";

type Props = {
  me: Me | null | undefined;
  today: string;
  draft: TripDraft;
  busy: boolean;
  problem: string | null;
  cities: CityChoice | null;
  ownKeys: boolean;
  quota: Quota | null;
  onDestination: (text: string) => void;
  onPatch: (patch: Partial<TripDraft>) => void;
  onSubmit: (mode: "plan" | "empty") => void;
  onChooseCity: (city: string, country: string) => void;
};

export default function PlanForm({
  me,
  today,
  draft,
  busy,
  problem,
  cities,
  ownKeys,
  quota,
  onDestination,
  onPatch,
  onSubmit,
  onChooseCity,
}: Props) {
  const hasFlights = Boolean(draft.arrive_time || draft.leave_time);
  const [flying, setFlying] = useState(hasFlights);
  const [seenFlights, setSeenFlights] = useState(hasFlights);
  // Open the flight section if times arrive from chat or restored storage.
  if (hasFlights && !seenFlights) {
    setSeenFlights(true);
    setFlying(true);
  }

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const button = (event.nativeEvent as globalThis.SubmitEvent).submitter;
    onSubmit(button?.getAttribute("name") === "by-hand" ? "empty" : "plan");
  };

  return (
    <form className="form plan-form" onSubmit={submit}>
      <label className="wide plan-to">
        Điểm đến
        <input
          name="destination"
          required
          maxLength={100}
          placeholder="Tên thành phố hoặc nước"
          autoComplete="off"
          value={draft.destination}
          onChange={(event) => onDestination(event.target.value)}
        />
      </label>
      {cities && (
        <div className="wide city-choice" role="status">
          <p>{cities.country} rộng quá cho một chuyến. Bạn muốn đi đâu?</p>
          {cities.choose.map((city) => (
            <button key={city} type="button" className="quiet" onClick={() => onChooseCity(city, cities.country)}>
              {city}
            </button>
          ))}
        </div>
      )}
      <label>
        Số ngày
        <input
          name="num_days"
          type="number"
          inputMode="numeric"
          required
          min={1}
          max={14}
          value={draft.num_days ?? ""}
          onChange={(event) => {
            const raw = event.target.value;
            if (!raw) return onPatch({ num_days: null });
            const n = Number(raw);
            if (Number.isInteger(n) && n >= 1 && n <= 14) onPatch({ num_days: n });
          }}
        />
      </label>
      <label>
        Ngày đi
        <input
          name="start_date"
          type="date"
          required
          min={today}
          value={draft.start_date ?? ""}
          onChange={(event) => onPatch({ start_date: event.target.value || null })}
        />
      </label>
      <label>
        Nhịp đi
        <select name="pace" value={draft.pace} onChange={(event) => onPatch({ pace: event.target.value as Pace })}>
          {PACES.map((item) => (
            <option key={item.value} value={item.value}>
              {item.label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Đi bằng
        <select
          name="transport"
          value={draft.transport ?? ""}
          onChange={(event) => {
            const value = event.target.value as "" | TransportChoice;
            onPatch({ transport: value || null });
          }}
        >
          {TRANSPORTS.map((item) => (
            <option key={item.label} value={item.value}>
              {item.label}
            </option>
          ))}
        </select>
      </label>
      <details className="wide flights" open={flying} onToggle={(event) => setFlying(event.currentTarget.open)}>
        <summary>Có giờ bay?</summary>
        <div>
          <label>
            Hạ cánh lúc
            <input
              name="arrive_time"
              type="time"
              value={draft.arrive_time ?? ""}
              onChange={(event) => onPatch({ arrive_time: event.target.value || null })}
            />
          </label>
          <label>
            Bay về lúc
            <input
              name="leave_time"
              type="time"
              value={draft.leave_time ?? ""}
              onChange={(event) => onPatch({ leave_time: event.target.value || null })}
            />
          </label>
        </div>
      </details>
      {problem && (
        <p className="problem wide" role="alert">
          {problem}
        </p>
      )}
      <div className="form-actions wide">
        <button type="submit" className="solid" disabled={busy || me === undefined}>
          {me === null ? "Đăng nhập để lập lịch" : busy ? "Đang gửi…" : "Lập lịch"}
        </button>
        <button type="submit" name="by-hand" className="quiet" disabled={busy || me === undefined}>
          Tự xếp lịch
        </button>
        <p className="place-muted wide">
          Lập lịch mất 1 đến 2 phút. Tự xếp thì có ngay chuyến trống, cần gì nhờ trợ lý.
        </p>
        {(ownKeys || quota) && (
          <p className="place-muted wide">
            {ownKeys ? "Đang dùng key riêng, không tính lượt." : quota && quotaText(quota)}{" "}
            <Link href="/keys">{ownKeys ? "Đổi key" : "Dùng key riêng"}</Link>
          </p>
        )}
      </div>
    </form>
  );
}
