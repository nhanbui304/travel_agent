"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useEffectEvent, useRef, useState, type SubmitEvent } from "react";
import { findCity } from "@/lib/cities";
import { readQuota, startEmpty, startPlan, type CityChoice } from "@/lib/jobs";
import { makesTripsFree, readKeys } from "@/lib/ownKeys";
import { signIn, type Me } from "@/lib/supabase/session";

const KEPT = "plan-form";

function keepForm(form: HTMLFormElement) {
  try {
    sessionStorage.setItem(KEPT, JSON.stringify(Object.fromEntries(new FormData(form))));
  } catch {
    // The form is then simply empty after signing in.
  }
}

/** Once the trip exists, the next one starts with an empty form. */
export function forgetForm() {
  try {
    sessionStorage.removeItem(KEPT);
  } catch {
    // Nothing was kept then either.
  }
}

/** How people usually get around there. Empty when this page does not know the place. */
function usualTransport(destination: string): string {
  const city = findCity(destination);
  return city ? (city.country ? "transit" : "motorbike") : "";
}

function restoreForm(form: HTMLFormElement) {
  try {
    const kept = JSON.parse(sessionStorage.getItem(KEPT) ?? "{}") as Record<string, string>;
    for (const [name, value] of Object.entries(kept)) {
      const field = form.elements.namedItem(name);
      // A day that has passed would be refused by the date field.
      if (field instanceof HTMLInputElement && field.type === "date" && value < field.min) continue;
      if (field && "value" in field) field.value = value;
    }
  } catch {
    // Start with an empty form.
  }
}

type Props = {
  me: Me | null | undefined;
  today: string;
  /** Called with what is in the destination field, so the map can follow it. */
  onDestination?: (text: string) => void;
};

export default function PlanForm({ me, today, onDestination }: Props) {
  const router = useRouter();
  const form = useRef<HTMLFormElement>(null);
  const [busy, setBusy] = useState(false);
  /** The button used last, because choosing a city sends the form again without one. */
  const byHand = useRef(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [cities, setCities] = useState<CityChoice | null>(null);
  const [flying, setFlying] = useState(false);
  /** Chosen by the visitor, so it no longer follows the destination. */
  const chosen = useRef(false);
  const [ownKeys, setOwnKeys] = useState(false);
  const [quota, setQuota] = useState<{ remaining: number; weekly: number } | null>(null);

  // Filled in again after signing in, or when a trip could not be made.
  const restored = useEffectEvent((text: string) => text && onDestination?.(text));
  useEffect(() => {
    if (!form.current) return;
    restoreForm(form.current);
    const kept = new FormData(form.current);
    const destination = String(kept.get("destination") ?? "");
    chosen.current = kept.get("transport") !== usualTransport(destination);
    if (kept.get("arrive_time") || kept.get("leave_time")) setFlying(true);
    restored(destination);
  }, []);
  useEffect(() => {
    if (!me) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the server does not know what this browser keeps
    setOwnKeys(makesTripsFree(readKeys()));
    readQuota().then((answer) => answer.ok && setQuota(answer.body));
  }, [me]);

  const toDestination = (text: string) => {
    setCities(null);
    const transport = form.current?.elements.namedItem("transport");
    if (!chosen.current && transport instanceof HTMLSelectElement) transport.value = usualTransport(text);
    onDestination?.(text);
  };

  const chooseCity = (city: string, country: string) => {
    const field = form.current?.elements.namedItem("destination");
    if (!(field instanceof HTMLInputElement)) return;
    // The country saves the server from guessing which Nice is meant.
    field.value = findCity(city) ? city : `${city}, ${country}`;
    toDestination(field.value);
    form.current?.requestSubmit();
  };

  const submit = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const target = event.currentTarget;
    const button = (event.nativeEvent as globalThis.SubmitEvent).submitter;
    if (button) byHand.current = button.getAttribute("name") === "by-hand";
    const value = (name: string) => String(new FormData(target).get(name) ?? "").trim();
    if (!value("destination")) {
      setProblem("Bạn muốn đi đâu? Nhập điểm đến nhé.");
      return;
    }
    setBusy(true);
    setProblem(null);
    setCities(null);
    keepForm(target);
    if (!me) {
      if (!(await signIn())) setProblem("Chưa mở được trang đăng nhập, thử lại nhé.");
    } else {
      const city = findCity(value("destination"));
      const answer = await (byHand.current ? startEmpty : startPlan)({
        destination: value("destination"),
        num_days: Number(value("num_days")),
        start_date: value("start_date"),
        pace: value("pace"),
        transport: value("transport") || null,
        country: city ? (city.country ?? "VN") : undefined,
        arrive_time: value("arrive_time") || undefined,
        leave_time: value("leave_time") || undefined,
      });
      if (!answer.ok) setProblem(answer.message);
      else if ("id" in answer.body) {
        if (!byHand.current) return router.push(`/new/${answer.body.id}`);
        forgetForm();
        return router.push(`/trip/${answer.body.id}`);
      }
      else setCities(answer.body);
    }
    setBusy(false);
  };

  return (
    <form ref={form} className="form plan-form" onSubmit={submit}>
      <label className="wide plan-to">
        Điểm đến
        <input
          name="destination"
          required
          maxLength={100}
          placeholder="Tên thành phố hoặc nước"
          autoComplete="off"
          onChange={(event) => toDestination(event.target.value)}
        />
      </label>
      {cities && (
        <div className="wide city-choice" role="status">
          <p>{cities.country} rộng quá cho một chuyến. Bạn muốn đi đâu?</p>
          {cities.choose.map((city) => (
            <button key={city} type="button" className="quiet" onClick={() => chooseCity(city, cities.country)}>
              {city}
            </button>
          ))}
        </div>
      )}
      <label>
        Số ngày
        <input name="num_days" type="number" inputMode="numeric" required min={1} max={14} defaultValue={3} />
      </label>
      <label>
        Ngày đi
        <input name="start_date" type="date" required min={today} defaultValue={today} />
      </label>
      <label>
        Nhịp đi
        <select name="pace" defaultValue="balanced">
          <option value="relaxed">Thong thả</option>
          <option value="balanced">Vừa phải</option>
          <option value="packed">Đi nhiều</option>
        </select>
      </label>
      <label>
        Đi bằng
        <select name="transport" defaultValue="" onChange={(event) => (chosen.current = event.target.value !== "")}>
          <option value="">Tùy nơi đến</option>
          <option value="motorbike">Xe máy</option>
          <option value="car">Ô tô</option>
          <option value="transit">Metro, xe buýt + đi bộ</option>
          <option value="taxi">Taxi</option>
          <option value="walk">Đi bộ</option>
        </select>
      </label>
      <details className="wide flights" open={flying} onToggle={(event) => setFlying(event.currentTarget.open)}>
        <summary>Có giờ bay?</summary>
        <div>
          <label>
            Hạ cánh lúc
            <input name="arrive_time" type="time" />
          </label>
          <label>
            Bay về lúc
            <input name="leave_time" type="time" />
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
            {ownKeys ? "Đang dùng key riêng, không tính lượt." : `Còn ${quota?.remaining}/${quota?.weekly} lượt lập lịch tuần này.`}{" "}
            <Link href="/keys">{ownKeys ? "Đổi key" : "Dùng key riêng"}</Link>
          </p>
        )}
      </div>
    </form>
  );
}
