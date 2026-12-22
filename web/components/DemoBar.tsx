"use client";

import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { keepTrip } from "@/lib/jobs";
import { signIn } from "@/lib/supabase/session";
import { useMe } from "@/lib/supabase/useMe";
import type { TripData } from "@/lib/trip";

type Props = { data: TripData; stored: boolean; children: ReactNode };

/** Shown on the sample trip, which anybody may change without signing in. */
export default function DemoBar({ data, stored, children }: Props) {
  const router = useRouter();
  const me = useMe();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const keep = async () => {
    setBusy(true);
    setProblem(null);
    if (!me) {
      // The changes stay in this browser, so they are still here after signing in.
      if (!(await signIn())) setProblem("Chưa mở được trang đăng nhập, thử lại nhé.");
    } else {
      const answer = await keepTrip(data);
      if (answer.ok) return router.push(`/trip/${answer.body.id}`);
      setProblem(answer.message);
    }
    setBusy(false);
  };

  return (
    <div className="view-only">
      <p>
        {stored
          ? "Chuyến mẫu để bạn thử kéo thả và sửa. Bản sửa chỉ lưu trên trình duyệt này."
          : "Trình duyệt không cho lưu, bản sửa sẽ mất khi đóng trang."}
      </p>
      <div className="draft">
        {me !== undefined && (
          <button type="button" className="link" disabled={busy} onClick={keep}>
            {me ? "Lưu thành chuyến của tôi" : "Đăng nhập để lưu"}
          </button>
        )}
        {children}
      </div>
      {problem && <p role="alert">{problem}</p>}
    </div>
  );
}
