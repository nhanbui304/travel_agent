"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { copyTrip } from "@/lib/sharing";
import { signIn } from "@/lib/supabase/session";
import { useMe } from "@/lib/supabase/useMe";

/** Shown to people who may look at a trip but not change it. */
export default function ViewOnlyBar({ id, signInToEdit }: { id: string; signInToEdit: boolean }) {
  const router = useRouter();
  const me = useMe();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const go = async () => {
    setBusy(true);
    setProblem(null);
    if (!me) {
      if (!(await signIn())) setProblem("Chưa mở được trang đăng nhập, thử lại nhé.");
    } else {
      const answer = await copyTrip(id);
      if (answer.ok) return router.push(`/trip/${answer.body.id}`);
      setProblem(answer.message);
    }
    setBusy(false);
  };

  return (
    <div className="view-only">
      <p>
        {signInToEdit
          ? "Bạn đang xem. Đăng nhập là sửa được chuyến này."
          : "Bạn đang xem. Muốn sửa thì tạo bản sao."}
      </p>
      {me !== undefined && (
        <button type="button" className="solid" disabled={busy} onClick={go}>
          {signInToEdit ? "Đăng nhập để sửa" : me ? "Tạo bản sao để sửa" : "Đăng nhập để tạo bản sao"}
        </button>
      )}
      {problem && <p role="alert">{problem}</p>}
    </div>
  );
}
