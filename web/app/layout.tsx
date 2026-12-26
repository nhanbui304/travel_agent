import type { Metadata, Viewport } from "next";
import { Barlow, Barlow_Condensed, Be_Vietnam_Pro, Lora, Nunito } from "next/font/google";
import Link from "next/link";
import { Suspense } from "react";
import AuthButton from "@/components/AuthButton";
import NightToggle from "@/components/NightToggle";
import SoundToggle from "@/components/SoundToggle";
import TextLook from "@/components/TextLook";
import { Mark } from "@/components/icons";
import { INSTALL_SCRIPT, LOOK_SCRIPT } from "@/lib/lookScript";
import "./globals.css";

// Close to the lettering on road signs, and complete for Vietnamese.
const body = Barlow({ subsets: ["vietnamese", "latin"], weight: ["400", "500", "600"], variable: "--font-text" });
const signs = Barlow_Condensed({ subsets: ["vietnamese", "latin"], weight: ["500", "600", "700"], variable: "--font-plate" });
// Other lettering to choose from. A browser loads one only when something is written in it.
const modern = Be_Vietnam_Pro({ subsets: ["vietnamese", "latin"], weight: ["400", "500", "600", "700"], variable: "--font-modern", preload: false });
const round = Nunito({ subsets: ["vietnamese", "latin"], variable: "--font-round", preload: false });
const serif = Lora({ subsets: ["vietnamese", "latin"], variable: "--font-serif", preload: false });

export const metadata: Metadata = {
  title: { default: "Đi đây đi đó", template: "%s | Đi đây đi đó" },
  description: "Viết một câu, có lịch đi chơi từng ngày trên bản đồ. Cả nhóm cùng sửa được.",
  // For the card that Facebook, Zalo and others show under a link. Its picture is opengraph-image.jpg.
  metadataBase: new URL("https://didaydido.vercel.app"),
  openGraph: { type: "website", siteName: "Đi đây đi đó", locale: "vi_VN" },
  appleWebApp: { capable: true, title: "Đi đây đi đó" },
};
/** The bar at the top of a phone. */
export const viewport: Viewport = { themeColor: "#0B4F9E" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // The script puts the chosen size and lettering on <html> before React sees it.
    <html lang="vi" className={[body, signs, modern, round, serif].map((font) => font.variable).join(" ")} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: `${LOOK_SCRIPT};${INSTALL_SCRIPT}` }} />
      </head>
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
            <Link href="/favourites" className="top-link is-loved">
              Yêu thích
            </Link>
            <Link href="/demo" className="top-link is-demo">
              Chuyến mẫu
            </Link>
          </nav>
          <TextLook />
          <NightToggle />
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
