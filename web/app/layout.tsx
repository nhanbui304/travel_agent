import type { Metadata } from "next";
import { Barlow, Barlow_Condensed } from "next/font/google";
import Link from "next/link";
import { Suspense } from "react";
import AuthButton from "@/components/AuthButton";
import SoundToggle from "@/components/SoundToggle";
import { Mark } from "@/components/icons";
import "./globals.css";

// Close to the lettering on road signs, and complete for Vietnamese.
const body = Barlow({ subsets: ["vietnamese", "latin"], weight: ["400", "500", "600"], variable: "--font" });
const signs = Barlow_Condensed({ subsets: ["vietnamese", "latin"], weight: ["500", "600", "700"], variable: "--font-sign" });

export const metadata: Metadata = {
  title: { default: "Đi đây đi đó", template: "%s | Đi đây đi đó" },
  description: "Lịch trình du lịch theo ngày, có bản đồ.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi" className={`${body.variable} ${signs.variable}`}>
      <body>
        <header className="top">
          <nav aria-label="Trang chính">
            <Link href="/" className="brand">
              <Mark size={30} />
              Đi đây đi đó
            </Link>
            <Link href="/trips" className="top-link">
              Chuyến của tôi
            </Link>
            <Link href="/demo" className="top-link is-demo">
              Chuyến mẫu
            </Link>
          </nav>
          <SoundToggle words />
          <Suspense>
            <AuthButton />
          </Suspense>
        </header>
        {children}
      </body>
    </html>
  );
}
