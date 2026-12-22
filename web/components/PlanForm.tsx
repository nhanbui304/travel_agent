"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useEffectEvent, useRef, useState, type SubmitEvent } from "react";
import { readQuota, startPlan } from "@/lib/jobs";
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
  const [problem, setProblem] = useState<string | null>(null);
  const [ownKeys, setOwnKeys] = useState(false);
  const [quota, setQuota] = useState<{ remaining: number; weekly: number } | null>(null);

  // Filled in again after signing in, or when a trip could not be made.
  const restored = useEffectEvent((text: string) => text && onDestination?.(text));
  useEffect(() => {
    if (!form.current) return;
    restoreForm(form.current);
    restored(String(new FormData(form.current).get("destination") ?? ""));
  }, []);
  useEffect(() => {
    if (!me) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the server does not know what this browser keeps
    setOwnKeys(makesTripsFree(readKeys()));
    readQuota().then((answer) => answer.ok && setQuota(answer.body));
  }, [me]);

  const submit = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const target = event.currentTarget;
    const value = (name: string) => String(new FormData(target).get(name) ?? "").trim();
    if (!value("destination")) {
      setProblem("Bạn muốn đi đâu? Nhập điểm đến nhé.");
      return;
    }
    setBusy(true);
    setProblem(null);
    keepForm(target);
    if (!me) {
      if (!(await signIn())) setProblem("Chưa mở được trang đăng nhập, thử lại nhé.");
    } else {
      const answer = await startPlan({
        destination: value("destination"),
        num_days: Number(value("num_days")),
        start_date: value("start_date"),
        pace: value("pace"),
        transport: value("transport"),
      });
      if (answer.ok) return router.push(`/new/${answer.body.id}`);
      setProblem(answer.message);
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
          placeholder="Tên thành phố hoặc tỉnh"
          autoComplete="off"
          onChange={(event) => onDestination?.(event.target.value)}
        />
      </label>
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
        <select name="transport" defaultValue="motorbike">
          <option value="motorbike">Xe máy</option>
          <option value="car">Ô tô</option>
          <option value="walk">Đi bộ</option>
        </select>
      </label>
      {problem && (
        <p className="problem wide" role="alert">
          {problem}
        </p>
      )}
      <div className="form-actions wide">
        <button type="submit" className="solid" disabled={busy || me === undefined}>
          {me === null ? "Đăng nhập để lập lịch" : busy ? "Đang gửi…" : "Lập lịch"}
        </button>
        <p className="place-muted">Thường mất 1 đến 2 phút.</p>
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
