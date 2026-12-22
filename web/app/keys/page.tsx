import type { Metadata } from "next";
import KeysForm from "@/components/KeysForm";

export const metadata: Metadata = { title: "Key riêng" };

export default function KeysPage() {
  return <KeysForm />;
}
