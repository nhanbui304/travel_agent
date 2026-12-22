import type { Metadata } from "next";
import TripView from "@/components/TripView";

export const metadata: Metadata = { title: "Lịch trình" };

export default async function TripPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <TripView key={id} id={id} />;
}
