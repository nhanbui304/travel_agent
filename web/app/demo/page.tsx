import type { Metadata } from "next";
import Demo from "@/components/Demo";

export const metadata: Metadata = { title: "Dùng thử" };

export default function DemoPage() {
  return <Demo />;
}
