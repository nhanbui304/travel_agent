import type { Metadata } from "next";
import CalendarArrival from "@/components/CalendarArrival";

export const metadata: Metadata = { title: "Google Lịch", robots: { index: false }, referrer: "no-referrer" };

export default function GoogleCalendarPage() {
  return <CalendarArrival />;
}
