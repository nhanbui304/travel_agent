import { redirect } from "next/navigation";
import Home from "@/components/Home";
import TourExample from "@/components/TourExample";
import { demoTrip } from "@/lib/demo";
import { parseTrip } from "@/lib/trip";

const TRIP_ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

type Props = { searchParams: Promise<{ [key: string]: string | string[] | undefined }> };

export default async function HomePage({ searchParams }: Props) {
  // Links shared from the old Streamlit app look like /?trip=<id>.
  const { trip } = await searchParams;
  if (typeof trip === "string" && TRIP_ID.test(trip)) redirect(`/trip/${trip.toLowerCase()}`);
  // Vietnam's date, whatever the time zone of the server.
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh" }).format(new Date());
  return <Home today={today} tourExample={<TourExample day={parseTrip(demoTrip).days[1]} />} />;
}
