import type { Metadata } from "next";
import { Be_Vietnam_Pro } from "next/font/google";
import Link from "next/link";
import { Suspense } from "react";
import AuthButton from "@/components/AuthButton";
import "./globals.css";

const font = Be_Vietnam_Pro({
  subsets: ["vietnamese", "latin"],
  weight: ["400", "500", "700"],
  variable: "--font",
});

export const metadata: Metadata = {
  title: { default: "Đi đây đi đó", template: "%s | Đi đây đi đó" },
  description: "Lịch trình du lịch theo ngày, có bản đồ.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi" className={font.variable}>
      <body>
        <header className="top">
          <nav aria-label="Trang chính">
            <Link href="/">Đi đây đi đó</Link>
            <Link href="/trips" className="top-link">
              Chuyến của tôi
            </Link>
          </nav>
          <Suspense>
            <AuthButton />
          </Suspense>
        </header>
        {children}
      </body>
    </html>
  );
}
