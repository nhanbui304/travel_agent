"use client";

import Link from "next/link";
import Scene from "@/components/Scene";

export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  return (
    <Scene title="Trang này bị lỗi">
      <p role="alert">Thử lại nhé. Nếu vẫn lỗi thì tải lại trang.</p>
      <div className="form-actions">
        <button type="button" className="solid" onClick={reset}>
          Thử lại
        </button>
        <Link href="/" className="quiet">
          Về trang chủ
        </Link>
      </div>
    </Scene>
  );
}
