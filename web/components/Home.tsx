"use client";

import "@/app/home.css";
import Link from "next/link";
import { useEffect, useEffectEvent, useRef, useState, type ReactNode } from "react";
import { findCity } from "@/lib/cities";
import { GUIDE_LINK } from "@/lib/guide";
import { canInstall, install } from "@/lib/install";
import { useMe } from "@/lib/supabase/useMe";
import { pictureProblem, takeTour } from "@/lib/tourPicture";
import { usePhone } from "@/lib/useSheet";
import CountryMap from "./CountryMap";
import InstallHelp from "./InstallHelp";
import PlanForm from "./PlanForm";
import TourForm from "./TourForm";

type Way = "plan" | "tour";
const WAYS: { way: Way; label: string }[] = [
  { way: "plan", label: "Nhập điểm đến" },
  { way: "tour", label: "Gửi ảnh lịch trình" },
];

type Props = {
  today: string;
  /** The example of a picture and its trip, which the server has already drawn. */
  tourExample?: ReactNode;
};

export default function Home({ today, tourExample }: Props) {
  const me = useMe();
  const phone = usePhone();
  const [installing, setInstalling] = useState(false);
  const gap = useRef<HTMLDivElement>(null);
  const start = useRef<HTMLDivElement>(null);
  const [way, setWay] = useState<Way>("plan");
  const [destination, setDestination] = useState("");
  const [image, setImage] = useState<File | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState<string | null>(null);

  const choose = (file: File | null) => {
    const wrong = file && pictureProblem(file);
    setProblem(wrong);
    if (!wrong) setImage(file);
  };

  // Back from signing in, with the picture chosen before.
  useEffect(() => {
    const kept = takeTour();
    if (!kept) return;
    /* eslint-disable react-hooks/set-state-in-effect -- the server does not know what this browser keeps */
    setWay("tour");
    setImage(kept.image);
    setFields(kept.fields);
    /* eslint-enable react-hooks/set-state-in-effect */
  }, []);

  // A picture may be dropped or pasted anywhere on the page.
  const take = useEffectEvent((event: Event, files: FileList | undefined) => {
    if (!files?.length) return;
    event.preventDefault();
    setWay("tour");
    choose(files[0]);
    start.current?.scrollIntoView?.({ block: "nearest" });
  });
  useEffect(() => {
    const paste = (event: ClipboardEvent) => take(event, event.clipboardData?.files);
    const drop = (event: DragEvent) => take(event, event.dataTransfer?.files);
    // Without this the browser would open the picture instead.
    const over = (event: DragEvent) => event.dataTransfer?.types.includes("Files") && event.preventDefault();
    window.addEventListener("paste", paste);
    window.addEventListener("drop", drop);
    window.addEventListener("dragover", over);
    return () => {
      window.removeEventListener("paste", paste);
      window.removeEventListener("drop", drop);
      window.removeEventListener("dragover", over);
    };
  }, []);

  const sendPicture = () => {
    setWay("tour");
    window.scrollTo?.({ top: 0 });
    // The form is only there to be focused after this render.
    setTimeout(() => start.current?.querySelector<HTMLElement>(".drop button")?.focus({ preventScroll: true }));
  };

  return (
    <main className="home">
      <section className="hero" aria-labelledby="plan-title">
        <div className="hero-text">
          <h1 id="plan-title">Bạn muốn đi đâu?</h1>
          <p>
            Nhập điểm đến, hoặc gửi ảnh lịch trình bạn thấy trên TikTok. App dựng thành lịch có giờ, quãng đường và bản đồ
            để bạn sửa theo ý.
          </p>
          <Link href={GUIDE_LINK} className="hero-guide">
            Lần đầu ghé? Đi thử một vòng
          </Link>
          {phone && canInstall() && (
            <button type="button" className="hero-install" onClick={async () => setInstalling(!(await install()))}>
              Cài app vào điện thoại
            </button>
          )}
          {installing && <InstallHelp onClose={() => setInstalling(false)} />}
        </div>
        <div ref={gap} className="hero-gap" />
        <div ref={start} className="start">
          <div className="ways" role="group" aria-label="Bắt đầu bằng">
            {WAYS.map((item) => (
              <button key={item.way} type="button" aria-pressed={way === item.way} onClick={() => setWay(item.way)}>
                {item.label}
              </button>
            ))}
          </div>
          {/* Both stay, so nothing typed is lost by looking at the other one. */}
          <div hidden={way !== "plan"}>
            <PlanForm me={me} today={today} onDestination={setDestination} />
          </div>
          <div hidden={way !== "tour"}>
            <TourForm me={me} today={today} image={image} problem={problem} fields={fields} onImage={choose} onProblem={setProblem} />
          </div>
        </div>
        <CountryMap to={way === "plan" ? findCity(destination) : null} gap={gap} />
      </section>
      <section className="tour" aria-labelledby="tour-title">
        <div className="band">
          <h2 id="tour-title">Lịch trình trên TikTok, đi thật có ổn không?</h2>
          <p>
            Chụp màn hình rồi gửi ảnh vào đây. App tìm từng địa điểm, tính đường đi, lùi giờ chỗ không kịp và báo chỗ đóng
            cửa. Không thích điểm nào thì đổi điểm đó. Tờ lịch của công ty tour cũng dùng được.
          </p>
          {tourExample}
          <button type="button" className="solid" onClick={sendPicture}>
            Gửi ảnh của bạn
          </button>
        </div>
      </section>
      <footer className="foot">
        <Link href="/trips">Chuyến của tôi</Link>
        <Link href="/favourites">Địa điểm yêu thích</Link>
        <Link href="/keys">Dùng key riêng</Link>
      </footer>
    </main>
  );
}
