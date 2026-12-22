"use client";

import Link from "next/link";
import { useMe } from "@/lib/supabase/useMe";
import PlanForm from "./PlanForm";
import TourForm from "./TourForm";

type Props = { today: string; demo: { destination: string; days: string[] } };

export default function Home({ today, demo }: Props) {
  const me = useMe();
  return (
    <main className="home">
      <section className="home-plan" aria-labelledby="plan-title">
        <h1 id="plan-title">Bạn muốn đi đâu?</h1>
        <PlanForm me={me} today={today} />
      </section>
      <aside className="home-demo" aria-labelledby="demo-title">
        <h2 id="demo-title">
          Xem thử chuyến {demo.destination} {demo.days.length} ngày
        </h2>
        <ol>
          {demo.days.map((title, index) => (
            <li key={title}>
              <span>Ngày {index + 1}</span>
              {title}
            </li>
          ))}
        </ol>
        <p>Kéo thả, đổi giờ, thêm bớt điểm thoải mái. Không cần đăng nhập.</p>
        <Link href="/demo" className="quiet">
          Dùng thử
        </Link>
      </aside>
      <TourForm me={me} today={today} />
    </main>
  );
}
