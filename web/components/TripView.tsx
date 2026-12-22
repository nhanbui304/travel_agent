"use client";

import { useEffect, useState } from "react";
import { loadTrip, type TripResult } from "@/lib/api";
import TripEditor from "./TripEditor";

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
  return <TripEditor original={result.data} />;
}
