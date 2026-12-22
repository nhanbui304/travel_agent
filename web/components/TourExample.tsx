import { dayColor, placeName, type Day } from "@/lib/trip";

// Which stops of the sample trip's second day are in the leaflet, and where they are on public/tour-map.webp in percent.
const SHOWN: { stop: number; x: number; y: number }[] = [
  { stop: 0, x: 56.4, y: 20 },
  { stop: 1, x: 36.6, y: 42.4 },
  { stop: 2, x: 63.4, y: 72.3 },
  { stop: 4, x: 59.8, y: 90.7 },
];

/** What goes in and what comes out when a tour's own schedule is sent. */
export default function TourExample({ day }: { day: Day }) {
  const stops = SHOWN.map((shown) => ({ ...shown, activity: day.activities[shown.stop] }));
  return (
    <div className="tour-example" style={{ "--day": dayColor(0) } as React.CSSProperties}>
      <figure>
        <div className="leaflet">
          <h3>CHƯƠNG TRÌNH THAM QUAN VŨNG TÀU</h3>
          <p>
            Ngày 1:
            <br />
            07h30: Quý khách dùng điểm tâm bánh khọt.
            <br />
            09h00: Đoàn tham quan Hải đăng, nghe thuyết minh.
            <br />
            10h30: Viếng Tượng Chúa Kitô Vua.
            <br />
            14h00: Tự do chụp hình tại Mũi Nghinh Phong.
          </p>
        </div>
        <figcaption>Ví dụ tờ lịch bạn gửi vào</figcaption>
      </figure>
      <svg className="tour-arrow" viewBox="0 0 64 32" fill="none" stroke="currentColor" strokeWidth="5" aria-hidden="true">
        <path d="M2 16h56M44 4l14 12-14 12" />
      </svg>
      <figure>
        <div className="tour-result">
          <ol>
            {stops.map(({ activity }, index) => (
              <li key={activity.id} className={activity.is_meal ? "is-meal" : undefined}>
                <span className="plate">{index + 1}</span>
                <time>{activity.start_time}</time>
                {placeName(activity)}
              </li>
            ))}
          </ol>
          <div className="tour-map">
            {/* eslint-disable-next-line @next/next/no-img-element -- a small picture already in the right size */}
            <img src="/tour-map.webp" alt="Bốn điểm trên bản đồ Vũng Tàu" width={560} height={560} loading="lazy" />
            {stops.map(({ activity, x, y }, index) => (
              <span
                key={activity.id}
                className={`tour-pin${activity.is_meal ? " is-meal" : ""}`}
                style={{ left: `${x}%`, top: `${y}%` }}
                aria-hidden="true"
              >
                <span className="plate">{index + 1}</span>
              </span>
            ))}
          </div>
        </div>
        <figcaption>Ví dụ lịch bạn nhận lại. Bản đồ: OpenFreeMap, OpenMapTiles, dữ liệu OpenStreetMap</figcaption>
      </figure>
    </div>
  );
}
