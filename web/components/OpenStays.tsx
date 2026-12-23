"use client";

import { useEffect, useEffectEvent, useMemo, useState } from "react";
import type { Draft } from "@/lib/extras";
import { searchNear } from "@/lib/nearby";
import { formatPhone, kmToStops, openStayDraft, openStays, STAY_KINDS, type OpenStay, type StayKind, type StayQuery } from "@/lib/travelSearch";
import { formatKm, type Trip } from "@/lib/trip";
import { useHotCard } from "@/lib/useHotCard";

const STEP = 10;

type Props = {
  trip: Trip;
  dates: Pick<StayQuery, "check_in" | "check_out">;
  onKeep: (draft: Draft) => Promise<string | null>;
  /** The ones in the list now, for the map. */
  onShow: (stays: OpenStay[]) => void;
  hot: string | null;
  onHot: (name: string | null) => void;
};

/** Places to stay near the stops, from open data: free, but without prices, photos and ratings. */
export default function OpenStays({ trip, dates, onKeep, onShow, hot, onHot }: Props) {
  const [found, setFound] = useState<OpenStay[] | "failed" | null>(null);
  const [kind, setKind] = useState<StayKind | null>(null);
  const [limit, setLimit] = useState(STEP);
  const [keeping, setKeeping] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const list = useHotCard(hot);

  useEffect(() => {
    let here = true;
    openStays(trip.id).then((answer) => here && setFound(answer.ok ? answer.body.stays : "failed"));
    return () => {
      here = false;
    };
  }, [trip.id]);

  const all = useMemo(() => {
    const near = (Array.isArray(found) ? found : []).map((stay) => ({ stay, far: kmToStops(trip, stay) ?? 0 }));
    return near.sort((a, b) => a.far - b.far);
  }, [found, trip]);
  const chosen = useMemo(() => all.filter(({ stay }) => !kind || stay.kind === kind), [all, kind]);
  const shown = useMemo(() => chosen.slice(0, limit), [chosen, limit]);
  const tell = useEffectEvent(onShow);
  useEffect(() => tell(shown.map(({ stay }) => stay)), [shown]);

  if (found === "failed") return <p className="place-muted">Chưa tải được danh sách chỗ ở quanh đây, bạn mở các trang ở trên nhé.</p>;
  if (!all.length) return null;
  const stops = trip.days.some((day) => day.activities.some(({ lat }) => lat !== undefined));
  const kinds = (Object.keys(STAY_KINDS) as StayKind[]).filter((key) => all.some(({ stay }) => stay.kind === key));
  const choose = (key: StayKind | null) => {
    setKind(key);
    setLimit(STEP);
  };
  return (
    <section className="open-stays" aria-labelledby="open-stays">
      <h3 id="open-stays">{stops ? "Chỗ ở gần các điểm trong lịch" : `Chỗ ở tại ${trip.destination}`}</h3>
      <p className="place-muted">
        Danh sách này lấy từ bản đồ mở nên chưa có giá và đánh giá, có chỗ có thể đã đổi tên hoặc nghỉ. Bạn xem ảnh và giá trên Google Maps trước khi đặt nhé.
      </p>
      {kinds.length > 1 && (
        <div className="choices" role="group" aria-label="Loại chỗ ở">
          {[null, ...kinds].map((key) => (
            <button key={key ?? "all"} type="button" aria-pressed={kind === key} onClick={() => choose(key)}>
              {key ? STAY_KINDS[key] : "Tất cả"}
            </button>
          ))}
        </div>
      )}
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
      <ul ref={list} className="found">
        {shown.map(({ stay, far }) => (
          <li
            key={stay.name}
            data-stay={stay.name}
            className={`stay is-plain${hot === stay.name ? " is-hot" : ""}`}
            onPointerEnter={(event) => event.pointerType === "mouse" && onHot(stay.name)}
            onPointerLeave={() => onHot(null)}
          >
            <h4>{stay.name}</h4>
            <p className="option-facts">
              <span>{STAY_KINDS[stay.kind]}</span>
              {stops && <span>Cách các điểm {formatKm(far)}</span>}
            </p>
            {stay.address && <p className="place-muted">{stay.address}</p>}
            <div className="form-actions">
              <button
                type="button"
                className="solid"
                aria-label={`Đưa ${stay.name} vào chuyến`}
                disabled={keeping !== null}
                onClick={async () => {
                  setKeeping(stay.name);
                  setProblem(await onKeep(openStayDraft(stay, dates)));
                  setKeeping(null);
                }}
              >
                {keeping === stay.name ? "Đang lưu…" : "Đưa vào chuyến"}
              </button>
              <a
                className="quiet"
                // By the spot: a name that Google does not know would otherwise open hotels of other provinces.
                href={searchNear(stay.name, stay, 17)}
                target="_blank"
                rel="noreferrer"
                aria-label={`Xem ảnh và giá của ${stay.name} trên Google Maps`}
              >
                Ảnh và giá
              </a>
              {stay.phone && (
                <a className="stay-phone" href={`tel:${stay.phone}`} aria-label={`Gọi ${stay.name}, ${formatPhone(stay.phone)}`}>
                  {formatPhone(stay.phone)}
                </a>
              )}
            </div>
          </li>
        ))}
      </ul>
      {chosen.length > limit && (
        <button type="button" className="quiet" onClick={() => setLimit(limit + STEP)}>
          Xem thêm {Math.min(STEP, chosen.length - limit)} chỗ
        </button>
      )}
      <p className="place-muted">Dữ liệu: Overture Maps.</p>
    </section>
  );
}
