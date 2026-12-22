"use client";

import { useEffect, useState } from "react";
import { loadTrip, type TripResult } from "@/lib/api";
import { currentUser, signIn, type Me } from "@/lib/supabase/session";
import TripEditor from "./TripEditor";

function Restricted() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  useEffect(() => {
    currentUser().then(setMe);
  }, []);
  return (
    <main className="notice">
      <h1>Chuyến này chỉ dành cho người được mời</h1>
      {me && <p>Bạn đang đăng nhập bằng {me.email}. Nhờ chủ chuyến mời đúng email này nhé.</p>}
      {me === null && (
        <>
          <p>Nếu bạn đã được mời, hãy đăng nhập bằng email đó.</p>
          <button type="button" className="primary" onClick={() => signIn()}>
            Đăng nhập
          </button>
        </>
      )}
    </main>
  );
}

export default function TripView({ id }: { id: string }) {
  const [result, setResult] = useState<TripResult | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let stale = false;
    loadTrip(id).then((next) => {
      if (!stale) setResult(next);
    });
    return () => {
      stale = true;
    };
  }, [id, attempt]);

  if (!result) return <main className="notice" aria-busy="true">Đang mở chuyến đi…</main>;
  if (result.status === "forbidden") return <Restricted />;
  if (result.status === "missing") {
    return (
      <main className="notice">
        <h1>Không tìm thấy chuyến đi này</h1>
        <p>Có thể link sai hoặc chuyến đã bị xóa.</p>
      </main>
    );
  }
  if (result.status === "error") {
    return (
      <main className="notice">
        <h1>Chưa tải được chuyến đi</h1>
        <p>Kiểm tra kết nối mạng rồi thử lại.</p>
        <button
          type="button"
          className="primary"
          onClick={() => {
            setResult(null);
            setAttempt((count) => count + 1);
          }}
        >
          Thử lại
        </button>
      </main>
    );
  }
  return <TripEditor original={result.data} onGone={setResult} />;
}
