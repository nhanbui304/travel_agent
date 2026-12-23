"use client";

import { useEffect, useState } from "react";
import { knownPlace, loadPlace, loadPlaceDetails, type PlaceInfo } from "@/lib/api";
import { parkingPath } from "@/lib/parking";
import { httpsUrl, placeName, type Activity } from "@/lib/trip";
import { Star } from "./icons";
import Parking from "./Parking";

export function mapsLink(activity: Pick<Activity, "title" | "location" | "place_id" | "lat" | "lon">): string | null {
  const point = activity.lat !== undefined && activity.lon !== undefined && `${activity.lat},${activity.lon}`;
  if (!activity.place_id && !point) return null;
  const params = new URLSearchParams({ api: "1", query: activity.place_id ? placeName(activity) : String(point) });
  if (activity.place_id) params.set("query_place_id", activity.place_id);
  return `https://www.google.com/maps/search/?${params}`;
}

/** Where the position is not exact, Google Maps knows better from the name and the address. */
export const searchLink = (name: string, address = "") =>
  `https://www.google.com/maps/search/?${new URLSearchParams({ api: "1", query: [name, address].filter(Boolean).join(", ") })}`;

const LONG_REVIEW = 220;

function ReviewText({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  if (text.length <= LONG_REVIEW) return <p>{text}</p>;
  return (
    <>
      <p className={open ? undefined : "clamped"}>{text}</p>
      <button type="button" className="link" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "Thu gọn" : "Xem thêm"}
      </button>
    </>
  );
}

type State = PlaceInfo | "loading" | "none" | "failed";

/** What is known about the place of an open stop. `savedOnly`: never offer to fetch more from Google. */
export default function PlaceDetails({ activity, city = "", savedOnly }: { activity: Activity; city?: string; savedOnly?: boolean }) {
  const placeId = activity.place_id;
  const [state, setState] = useState<State>(() => (placeId ? (knownPlace(placeId) ?? "loading") : "none"));
  const [fetching, setFetching] = useState<"idle" | "busy" | "failed">("idle");

  useEffect(() => {
    if (!placeId || knownPlace(placeId)) return;
    let stale = false;
    loadPlace(placeId).then(
      (info) => !stale && setState(info ?? "none"),
      () => !stale && setState("failed"),
    );
    return () => {
      stale = true;
    };
  }, [placeId]);

  const parking = parkingPath({ ...activity, name: placeName(activity), city });
  const info = typeof state === "object" ? state : null;
  const details = info?.details;
  const canLoad = !savedOnly && info?.can_load;
  const address = details?.address || info?.place.address;
  const hours = details?.hours || info?.place.hours;
  const link = mapsLink(activity);
  const menuUrl = httpsUrl(details?.menu_url ?? undefined);

  const fetchMore = async () => {
    if (!info) return;
    setFetching("busy");
    try {
      setState(await loadPlaceDetails(info));
      setFetching("idle");
    } catch {
      setFetching("failed");
    }
  };

  return (
    <div className="place" aria-busy={state === "loading"}>
      {state === "loading" && <p className="place-muted">Đang tải thông tin…</p>}
      {state === "failed" && <p className="place-muted">Chưa tải được thông tin địa điểm này.</p>}
      {details && details.photos.length > 0 && (
        <ul className="place-photos">
          {details.photos.map((url) => (
            <li key={url}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={httpsUrl(url)}
                alt={`Ảnh ${placeName(activity)}`}
                loading="lazy"
                referrerPolicy="no-referrer"
                onError={(event) => event.currentTarget.parentElement?.remove()}
              />
            </li>
          ))}
        </ul>
      )}
      {details?.description && (
        <p>
          {details.description}
          {details.description_auto && <span className="place-muted"> (AI tóm tắt)</span>}
        </p>
      )}
      {(address || info) && (
        <dl>
          {address && (
            <div>
              <dt>Địa chỉ</dt>
              <dd>{address}</dd>
            </div>
          )}
          {info && (
            <div>
              <dt>Giờ mở cửa</dt>
              <dd>{hours || "Chưa rõ"}</dd>
            </div>
          )}
        </dl>
      )}
      {(info || !placeId) && parking && <Parking key={parking} path={parking} savedOnly={savedOnly} />}
      {details && details.menu_highlights.length > 0 && (
        <p>
          Món nổi bật:{" "}
          {details.menu_highlights.map((item) => [item.title, item.price].filter(Boolean).join(" ")).join(", ")}
        </p>
      )}
      {details && details.reviews.length > 0 && (
        <ul className="place-reviews">
          {details.reviews.map((review, index) => (
            <li key={index}>
              <ReviewText text={review.text} />
              <p className="place-muted">
                {review.rating && (
                  <>
                    <Star /> {review.rating}{" "}
                  </>
                )}
                {[review.author_first_name, review.relative_date].filter(Boolean).join(", ")}
              </p>
            </li>
          ))}
        </ul>
      )}
      {info && !details && !canLoad && (
        <p className="place-muted">App chưa lưu ảnh và đánh giá của chỗ này, bạn xem trên Google Maps nhé.</p>
      )}
      {canLoad && (
        <button type="button" className="quiet" disabled={fetching === "busy"} onClick={fetchMore}>
          {fetching === "busy" ? "Đang tải…" : "Tải ảnh và đánh giá"}
        </button>
      )}
      {fetching === "failed" && <p role="alert">Chưa tải được ảnh và đánh giá, thử lại sau.</p>}
      {(link || menuUrl) && (
        <p className="place-links">
          {link && (
            <a href={link} target="_blank" rel="noreferrer">
              Mở trên Google Maps
            </a>
          )}
          {menuUrl && (
            <a href={menuUrl} target="_blank" rel="noreferrer">
              Xem menu
            </a>
          )}
        </p>
      )}
    </div>
  );
}
