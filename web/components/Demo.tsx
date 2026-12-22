"use client";

import dynamic from "next/dynamic";
import { demoTrip } from "@/lib/demo";

// The visitor's own changes are only known in the browser, so the server cannot draw this page.
const TripEditor = dynamic(() => import("./TripEditor"), {
  ssr: false,
  loading: () => <main className="notice">Đang mở chuyến mẫu…</main>,
});

export default function Demo() {
  return <TripEditor original={demoTrip} />;
}
