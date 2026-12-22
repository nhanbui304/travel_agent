import { dayColor, formatKm, placeName, type Day } from "@/lib/trip";

// The first stops of the sample trip's second day: when the picture has them, when they really fit,
// and where they are on public/tour-map.webp in percent. The later hour is what the app's own check gives.
const SHOWN: { says: string; fits?: string; x: number; y: number }[] = [
  { says: "07:30", x: 56.4, y: 20 },
  { says: "08:30", x: 36.6, y: 42.4 },
  { says: "09:00", fits: "09:35", x: 63.4, y: 72.3 },
  { says: "11:30", x: 76.1, y: 21.8 },
  { says: "13:30", x: 59.8, y: 90.7 },
];

/** What goes in and what comes out when a picture of a schedule is sent. */
export default function TourExample({ day }: { day: Day }) {
  const stops = SHOWN.map((shown, index) => ({ ...shown, activity: day.activities[index], leg: day.legs[index] }));
  const late = stops.find((stop) => stop.fits)!;
  return (
    <div className="tour-example" style={{ "--day": dayColor(0) } as React.CSSProperties}>
      <figure>
        <div className="shot">
          <h3>1 ngày ở Vũng Tàu đi đâu?</h3>
          <ul>
            {stops.map(({ says, activity }) => (
              <li key={activity.id}>
                <b>{says}</b> {placeName(activity)}
              </li>
            ))}
          </ul>
        </div>
        <figcaption>Ví dụ ảnh bạn chụp lại</figcaption>
      </figure>
      <svg className="tour-arrow" viewBox="0 0 64 32" fill="none" stroke="currentColor" strokeWidth="5" aria-hidden="true">
        <path d="M2 16h56M44 4l14 12-14 12" />
      </svg>
      <figure>
        <div className="tour-result">
          <ol>
            {stops.map(({ activity, says, fits, leg }, index) => (
              <li key={activity.id} className={activity.is_meal ? "is-meal" : undefined}>
                <span className="plate">{index + 1}</span>
                <time className={fits ? "is-moved" : undefined}>{fits ?? says}</time>
                <span>
                  {placeName(activity)}
                  {leg && index < stops.length - 1 && (
                    <small>
                      {formatKm(leg[1])}, {leg[0]} phút tới điểm sau
                    </small>
                  )}
                </span>
              </li>
            ))}
          </ol>
          <div className="tour-map">
            {/* eslint-disable-next-line @next/next/no-img-element -- a small picture already in the right size */}
            <img src="/tour-map.webp" alt="Năm điểm trên bản đồ Vũng Tàu" width={560} height={560} loading="lazy" />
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
          <p className="day-warning">
            Đã lùi {placeName(late.activity)} từ {late.says} sang {late.fits} để kịp đường đi
          </p>
        </div>
        <figcaption>Ví dụ lịch bạn nhận lại. Bản đồ: OpenFreeMap, OpenMapTiles, dữ liệu OpenStreetMap</figcaption>
      </figure>
    </div>
  );
}
