"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { keepTrip } from "@/lib/jobs";
import { signIn, type Me } from "@/lib/supabase/session";
import type { TripData } from "@/lib/trip";

type Props = { data: TripData; me: Me | null; onProblem: (problem: string) => void };

/** Keeps the sample trip, which anybody may change without signing in, as one's own. */
export default function KeepTrip({ data, me, onProblem }: Props) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);

  const keep = async () => {
    setBusy(true);
    if (!me) {
      // The changes stay in this browser, so they are still here after signing in.
      if (!(await signIn())) onProblem("Chưa mở được trang đăng nhập, thử lại nhé.");
    } else {
      const answer = await keepTrip(data);
      if (answer.ok) return router.push(`/trip/${answer.body.id}`);
      onProblem(answer.message);
    }
    setBusy(false);
  };

  return (
    <button type="button" className="quiet" disabled={busy} onClick={keep}>
      {me ? "Lưu chuyến này" : "Đăng nhập để lưu"}
    </button>
  );
}
