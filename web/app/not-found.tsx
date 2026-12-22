import type { Metadata } from "next";
import Link from "next/link";
import Scene from "@/components/Scene";

export const metadata: Metadata = { title: "Không có trang này" };

export default function NotFound() {
  return (
    <Scene title="Không có trang này">
      <p>Có thể link sai hoặc trang đã bị bỏ.</p>
      <div className="form-actions">
        <Link href="/" className="solid">
          Về trang chủ
        </Link>
        <Link href="/trips" className="quiet">
          Chuyến của tôi
        </Link>
      </div>
    </Scene>
  );
}
