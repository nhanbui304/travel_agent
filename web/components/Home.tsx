"use client";

import "@/app/home.css";
import Link from "next/link";
import { useRef, useState, type ReactNode } from "react";
import { findCity } from "@/lib/cities";
import { useMe } from "@/lib/supabase/useMe";
import CountryMap, { type Sample } from "./CountryMap";
import PlanForm from "./PlanForm";
import TourForm from "./TourForm";

type Props = {
  today: string;
  /** The sample trip's sign on the map. */
  sample: Sample | null;
  /** The sample trip and the tour example, which the server has already drawn. */
  sampleTrip?: ReactNode;
  tourExample?: ReactNode;
};

export default function Home({ today, sample, sampleTrip, tourExample }: Props) {
  const me = useMe();
  const gap = useRef<HTMLDivElement>(null);
  const [destination, setDestination] = useState("");
  return (
    <main className="home">
      <section className="hero" aria-labelledby="plan-title">
        <div className="hero-text">
          <h1 id="plan-title">Bạn muốn đi đâu?</h1>
          <p>Nhập điểm đến, nhận lịch từng ngày có giờ, quãng đường và bản đồ. Rồi kéo thả sửa theo ý bạn.</p>
        </div>
        <div ref={gap} className="hero-gap" />
        <PlanForm me={me} today={today} onDestination={setDestination} />
        <CountryMap to={findCity(destination)} gap={gap} sample={sample} />
      </section>
      {sampleTrip}
      <TourForm me={me} today={today} example={tourExample} />
      <footer className="foot">
        <Link href="/trips">Chuyến của tôi</Link>
        <Link href="/keys">Dùng key riêng</Link>
        <Link href="/demo">Chuyến mẫu</Link>
      </footer>
    </main>
  );
}
