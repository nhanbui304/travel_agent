import type { Metadata } from "next";
import MyTrips from "@/components/MyTrips";

export const metadata: Metadata = { title: "Chuyến của tôi" };

export default function TripsPage() {
  return <MyTrips />;
}
