import { redirect } from "next/navigation";

const TRIP_ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

type Props = { searchParams: Promise<{ [key: string]: string | string[] | undefined }> };

export default async function HomePage({ searchParams }: Props) {
  // Links shared from the Streamlit app look like /?trip=<id>.
  const { trip } = await searchParams;
  if (typeof trip === "string" && TRIP_ID.test(trip)) redirect(`/trip/${trip.toLowerCase()}`);
  return (
    <main className="notice">
      <h1>Đi đây đi đó</h1>
      <p>Trang chủ đang được làm. Bạn vẫn mở được chuyến đi bằng link đã chia sẻ.</p>
    </main>
  );
}
