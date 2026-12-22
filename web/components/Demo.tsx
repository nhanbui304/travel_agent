"use client";

import { useSyncExternalStore } from "react";
import { demoTrip } from "@/lib/demo";
import Opening from "./Opening";
import TripEditor from "./TripEditor";

const never = () => () => {};

export default function Demo() {
  // The visitor's own changes are only known in the browser, so the server cannot draw this page.
  const inBrowser = useSyncExternalStore(never, () => true, () => false);
  return inBrowser ? <TripEditor original={demoTrip} welcome /> : <Opening>Đang mở chuyến mẫu…</Opening>;
}
