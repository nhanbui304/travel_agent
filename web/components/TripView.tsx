"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { loadTrip, type TripResult } from "@/lib/api";
import { useMe } from "@/lib/supabase/useMe";
import Opening from "./Opening";
import Scene from "./Scene";
import SignInButton from "./SignInButton";
import TripEditor from "./TripEditor";

const Home = () => (
  <Link href="/" className="quiet">
    Về trang chủ
  </Link>
);

function Restricted() {
  const me = useMe();
  return (
    <Scene title="Chuyến này chỉ dành cho người được mời">
      {me && <p>Bạn đang đăng nhập bằng {me.email}. Nhờ chủ chuyến mời đúng email này nhé.</p>}
      {me === null && <p>Nếu bạn đã được mời, hãy đăng nhập bằng email đó.</p>}
      <div className="form-actions">
        {me === null && (
          <SignInButton />
        )}
        <Home />
      </div>
    </Scene>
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

  if (!result) return <Opening>Đang mở chuyến đi…</Opening>;
  if (result.status === "forbidden") return <Restricted />;
  if (result.status === "missing") {
    return (
      <Scene title="Không tìm thấy chuyến đi này">
        <p>Có thể link sai hoặc chuyến đã bị xóa.</p>
        <div className="form-actions">
          <Link href="/trips" className="solid">
            Chuyến của tôi
          </Link>
          <Home />
        </div>
      </Scene>
    );
  }
  if (result.status === "error") {
    return (
      <Scene title="Chưa tải được chuyến đi">
        <p role="alert">Kiểm tra kết nối mạng rồi thử lại.</p>
        <div className="form-actions">
          <button
            type="button"
            className="solid"
            onClick={() => {
              setResult(null);
              setAttempt((count) => count + 1);
            }}
          >
            Thử lại
          </button>
          <Home />
        </div>
      </Scene>
    );
  }
  return <TripEditor original={result.data} welcome onGone={setResult} />;
}
