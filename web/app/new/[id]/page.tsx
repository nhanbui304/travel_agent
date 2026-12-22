import type { Metadata } from "next";
import JobProgress from "@/components/JobProgress";

export const metadata: Metadata = { title: "Đang lập lịch" };

export default async function NewTripPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <JobProgress key={id} id={id} />;
}
