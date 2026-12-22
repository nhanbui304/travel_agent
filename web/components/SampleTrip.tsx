import Link from "next/link";
import { dayColor, daySummary, formatKm, photoUrl, placeName, TRANSPORT, type Day, type Trip } from "@/lib/trip";
import Photo from "./Photo";

function DayStrip({ day, index }: { day: Day; index: number }) {
  return (
    <section style={{ "--day": dayColor(index) } as React.CSSProperties} aria-labelledby={`sample-day-${index}`}>
      <div className="strip-title">
        <span className="plate" aria-hidden="true">
          {day.day_number}
        </span>
        <div>
          <h3 id={`sample-day-${index}`}>
            Ngày {day.day_number}: {day.title}
          </h3>
          <p>{daySummary(day)}</p>
        </div>
      </div>
      {/* Can be scrolled with the keyboard as well. */}
      <div className="strip" role="region" aria-label={`Các điểm của ngày ${day.day_number}`} tabIndex={0}>
        <ol>
          {day.activities.map((stop, position) => {
            const leg = day.legs[position];
            const last = position === day.activities.length - 1;
            return (
              <li key={stop.id} className={stop.is_meal ? "is-meal" : undefined}>
                <span className="strip-photo">
                  <Photo src={photoUrl(stop.thumbnail, 540, 352)} className="" />
                </span>
                <div className="strip-road">{leg && !last && <span>{formatKm(leg[1])}</span>}</div>
                <time>{stop.start_time}</time>
                <p>{placeName(stop)}</p>
              </li>
            );
          })}
        </ol>
      </div>
    </section>
  );
}

/** The sample trip as it really is, to be looked at before making one. */
export default function SampleTrip({ trip }: { trip: Trip }) {
  const stops = trip.days.reduce((sum, day) => sum + day.activities.length, 0);
  return (
    <div className="band sample" id="sample">
      <div className="sample-head">
        <div>
          <h2>
            {trip.destination}, {`${trip.days.length}\u00a0ngày`} {TRANSPORT[trip.transport ?? ""]}
          </h2>
          <p>
            {stops} điểm dừng, có giờ, ảnh và số km từng chặng. Mở ra kéo thả thử, không cần đăng nhập.
          </p>
        </div>
        <Link href="/demo" className="solid">
          Mở chuyến mẫu
        </Link>
      </div>
      {trip.days.map((day, index) => (
        <DayStrip key={day.day_number} day={day} index={index} />
      ))}
    </div>
  );
}
