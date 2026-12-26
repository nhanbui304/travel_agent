"use client";

import { useEffect } from "react";
import { setLook, useDark } from "@/lib/look";
import { DayNight } from "./icons";

/** One click between light and dark. "Theo máy" is under "Aa", where a phone finds all three. */
export default function NightToggle() {
  const dark = useDark();
  useEffect(() => {
    // The bar of the browser on a phone; the light one is in app/layout.tsx.
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#151E26" : "#0B4F9E");
  }, [dark]);
  return (
    <button type="button" className="night" onClick={() => setLook("theme", dark ? "light" : "dark")}>
      <DayNight dark={dark} />
      {dark ? "Sáng" : "Tối"}
    </button>
  );
}
