"use client";

import { useEffect, useState } from "react";
import { searchPlaces, type PlaceSummary } from "@/lib/api";
import { formatRating } from "@/lib/trip";
import { Star } from "./icons";

type Props = {
  city: string;
  label: string;
  busy: boolean;
  onChoose: (place: PlaceSummary) => void;
  onCancel: () => void;
  /** Looks beyond the saved places. */
  onAsk?: (name: string) => void;
};

type Found = { query: string; places: PlaceSummary[] | null };

/** Searches the places already saved and open data, which costs nothing. */
export default function PlacePicker({ city, label, busy, onChoose, onCancel, onAsk }: Props) {
  const [text, setText] = useState("");
  const [found, setFound] = useState<Found | null>(null);
  const query = text.trim();

  useEffect(() => {
    if (query.length < 2) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      searchPlaces(city, query, controller.signal).then(
        (places) => setFound({ query, places }),
        () => !controller.signal.aborted && setFound({ query, places: null }),
      );
    }, 300);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [city, query]);

  // Older results stay up while the next search runs, so the list does not flicker.
  const shown = query.length >= 2 ? found : null;
  return (
    <div className="picker">
      <label>
        {label}
        <input
          type="search"
          autoFocus
          value={text}
          placeholder="Tên quán, điểm tham quan"
          maxLength={100}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => event.key === "Escape" && onCancel()}
        />
      </label>
      <div role="status">
        {shown?.places === null && <p className="place-muted">Chưa tìm được, thử lại nhé.</p>}
        {shown?.places?.length === 0 && (
          <p className="place-muted">Không có “{shown.query}” trong các địa điểm đã biết ở {city}.</p>
        )}
      </div>
      {shown?.places?.length === 0 && onAsk && (
        <button type="button" className="quiet" onClick={() => onAsk(shown.query)}>
          Nhờ trợ lý tìm “{shown.query}”
        </button>
      )}
      {shown?.places && shown.places.length > 0 && (
        <ul className="picker-results">
          {shown.places.map((place) => (
            <li key={place.place_id || `${place.lat},${place.lon},${place.name}`}>
              <button type="button" disabled={busy} onClick={() => onChoose(place)}>
                <span className="picker-name">{place.name}</span>
                {place.rating !== null && (
                  <span className="place-muted">
                    <Star /> {formatRating(place.rating, place.reviews ?? undefined)}
                  </span>
                )}
                {place.address && <span className="place-muted picker-address">{place.address}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
      {shown?.places?.some((place) => !place.place_id) && (
        <p className="place-muted">Chỗ chưa có điểm đánh giá lấy từ Overture Maps và OpenStreetMap.</p>
      )}
    </div>
  );
}
