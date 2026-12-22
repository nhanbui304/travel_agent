"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";
import { exactPrice, type Draft } from "@/lib/extras";
import { findStays, googleHotels, kmToStops, sortStays, stayDates, stayDraft, type StayFound, type StayOrder, type StayQuery } from "@/lib/travelSearch";
import { formatKm, formatRating, httpsUrl, photoUrl, type Trip } from "@/lib/trip";
import { useResultsInView } from "@/lib/useResultsInView";
import { Star } from "./icons";
import Photo from "./Photo";

const ORDERS: Record<StayOrder, string> = { near: "Gần các điểm", price: "Rẻ nhất", rating: "Đánh giá cao" };

type Props = {
  trip: Trip;
  people: number;
  onKeep: (draft: Draft) => Promise<string | null>;
  onBack: () => void;
  onFound: (stays: StayFound[]) => void;
  /** The one pointed at, here or on the map. */
  hot: string | null;
  onHot: (name: string | null) => void;
};

export default function StayFinder({ trip, people, onKeep, onBack, onFound, hot, onHot }: Props) {
  const [query, setQuery] = useState<StayQuery>(() => ({ ...stayDates(trip), people: Math.min(people, 9), area: "" }));
  // With the dates they were found for, which may be changed in the form since.
  const [found, setFound] = useState<{ query: StayQuery; stays: StayFound[] } | null>(null);
  const [order, setOrder] = useState<StayOrder>("near");
  const [busy, setBusy] = useState(false);
  const [keeping, setKeeping] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const results = useResultsInView<HTMLDivElement>(found);
  const list = useRef<HTMLUListElement>(null);

  const tell = useEffectEvent(onFound);
  useEffect(() => () => tell([]), []);
  // Pointed at on the map.
  useEffect(() => {
    const card = [...(list.current?.children ?? [])].find((other) => (other as HTMLElement).dataset.stay === hot);
    if (card && !card.matches(":hover, :focus-within")) card.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [hot]);

  const change = (more: Partial<StayQuery>) => setQuery((old) => ({ ...old, ...more }));
  const search = async () => {
    setBusy(true);
    setProblem(null);
    const answer = await findStays(trip.id, query);
    setBusy(false);
    if (!answer.ok) return setProblem(answer.message);
    setFound({ query, stays: answer.body.stays });
    onFound(answer.body.stays);
  };

  const stays = found && sortStays(trip, found.stays, order);
  return (
    <div className="desk finder">
      <button type="button" className="link" onClick={onBack}>
        Về danh sách đặt chỗ
      </button>
      <h2>Tìm chỗ ở tại {trip.destination}</h2>
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault();
          search();
        }}
      >
        <label>
          Nhận phòng
          <input type="date" required value={query.check_in} onChange={(event) => change({ check_in: event.target.value })} />
        </label>
        <label>
          Trả phòng
          <input type="date" required min={query.check_in} value={query.check_out} onChange={(event) => change({ check_out: event.target.value })} />
        </label>
        <label>
          Khu vực (không bắt buộc)
          <input maxLength={80} placeholder="gần biển, phố cổ" value={query.area} onChange={(event) => change({ area: event.target.value })} />
        </label>
        <label>
          Số người
          <input type="number" inputMode="numeric" required min={1} max={9} value={query.people || ""} onChange={(event) => change({ people: Number(event.target.value) })} />
        </label>
        <div className="form-actions wide">
          <button type="submit" className="solid" disabled={busy}>
            {busy ? "Đang tìm…" : "Tìm chỗ ở"}
          </button>
          <a className="quiet" href={googleHotels(trip.destination, query)} target="_blank" rel="noreferrer">
            Mở Google Hotels
          </a>
        </div>
      </form>
      <div role="status" ref={results}>
        {busy && <p className="place-muted">Đang hỏi giá trên Google, mất khoảng 10 giây…</p>}
        {!busy && found?.stays.length === 0 && (
          <p className="place-muted">Không thấy chỗ nào cho những ngày này. Bạn thử bỏ khu vực hoặc đổi ngày nhé.</p>
        )}
      </div>
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
      {found && stays && stays.length > 0 && (
        <>
          <div className="choices" role="group" aria-label="Xếp theo">
            {(Object.keys(ORDERS) as StayOrder[]).map((key) => (
              <button key={key} type="button" aria-pressed={order === key} onClick={() => setOrder(key)}>
                {ORDERS[key]}
              </button>
            ))}
          </div>
          <ul ref={list} className="found">
            {stays.map((stay) => {
              const far = kmToStops(trip, stay);
              const site = httpsUrl(stay.link);
              return (
                <li
                  key={stay.name}
                  data-stay={stay.name}
                  className={`stay${hot === stay.name ? " is-hot" : ""}`}
                  onPointerEnter={(event) => event.pointerType === "mouse" && onHot(stay.name)}
                  onPointerLeave={() => onHot(null)}
                >
                  <Photo className="photo-stay" src={photoUrl(stay.thumbnail, 240, 240)} />
                  <div>
                    <h3>{stay.name}</h3>
                    <p className="option-facts">
                      {stay.rating !== undefined && (
                        <span>
                          <Star /> {formatRating(stay.rating, stay.reviews)}
                        </span>
                      )}
                      {stay.stars !== undefined && <span>{stay.stars} sao</span>}
                      {far !== undefined && <span>Cách các điểm {formatKm(far)}</span>}
                    </p>
                    {stay.total !== undefined ? (
                      <p className="found-price">
                        <b>{exactPrice(stay.total, stay.currency)}</b> cả kỳ ở
                        {stay.per_night !== undefined && stay.per_night !== stay.total && <small>{exactPrice(stay.per_night, stay.currency)} mỗi đêm</small>}
                      </p>
                    ) : (
                      <p className="place-muted">Chưa có giá cho ngày này</p>
                    )}
                    <div className="form-actions">
                      <button
                        type="button"
                        className="solid"
                        aria-label={`Đưa ${stay.name} vào chuyến`}
                        disabled={keeping !== null}
                        onClick={async () => {
                          setKeeping(stay.name);
                          setProblem(await onKeep(stayDraft(stay, found.query)));
                          setKeeping(null);
                        }}
                      >
                        {keeping === stay.name ? "Đang lưu…" : "Đưa vào chuyến"}
                      </button>
                      {site && (
                        <a className="quiet" href={site} target="_blank" rel="noreferrer" aria-label={`Trang của ${stay.name}`}>
                          Xem trang
                        </a>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
          <p className="place-muted">Giá từ Google Hotels, có thể đổi khi bạn đặt. App chỉ ghi lại, bạn đặt phòng trên trang của họ.</p>
        </>
      )}
    </div>
  );
}
