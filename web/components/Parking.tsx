"use client";

import { useEffect, useState } from "react";
import { askParking, knownParking, loadParking, type ParkingInfo } from "@/lib/parking";
import { searchNear } from "@/lib/nearby";
import { httpsUrl } from "@/lib/trip";

const LEVELS = {
  yes: "Có chỗ gửi xe hơi tại quán",
  maybe: "Có thể có chỗ đậu xe hơi, nên gọi quán hỏi trước",
  hard: "Khách kể khó đậu xe hơi",
  unknown: "Chưa thấy ai nhắc tới chỗ đậu xe hơi ở đây, nên gọi quán hỏi trước",
};

const FROM = { google: "Google Maps", reviews: "Google Maps", web: "bài viết" };

/** Where to leave a car near the place of this path, see parkingPath. Parking at the kerb is never offered, because it may be forbidden. */
export default function Parking({ path, savedOnly }: { path: string; savedOnly?: boolean }) {
  const [info, setInfo] = useState<ParkingInfo | null>(() => knownParking(path) ?? null);
  const [asking, setAsking] = useState<"idle" | "busy" | "failed">("idle");

  useEffect(() => {
    if (knownParking(path)) return;
    let stale = false;
    loadParking(path).then(
      (found) => !stale && setInfo(found),
      () => {},
    );
    return () => {
      stale = true;
    };
  }, [path]);

  if (!info) return null;
  const { answer, car_parks: parks, at } = info;
  const canAsk = info.can_ask && !savedOnly;
  if (!answer && !parks.length && !canAsk && !at) return null;

  const ask = async () => {
    setAsking("busy");
    try {
      setInfo(await askParking(path, info));
      setAsking("idle");
    } catch {
      setAsking("failed");
    }
  };

  return (
    <section className="place" aria-label="Chỗ đậu xe hơi" aria-busy={asking === "busy"}>
      {answer && (
        <p>
          <strong>{LEVELS[answer.level]}</strong>
        </p>
      )}
      {answer?.google_lot && (
        <p className="place-muted">
          <span translate="no">Google Maps</span> ghi quán có bãi đỗ xe, không nói rõ có nhận xe hơi không.
        </p>
      )}
      {answer && answer.remarks.length > 0 && (
        <ul className="place-reviews">
          {answer.remarks.map((remark) => {
            const link = httpsUrl(remark.url);
            const from = [remark.by, remark.when, FROM[remark.source]].filter(Boolean).join(", ");
            return (
              <li key={remark.quote}>
                <p>“{remark.quote}”</p>
                <p className="place-muted">
                  {link ? (
                    <a href={link} target="_blank" rel="noreferrer">
                      {from}
                    </a>
                  ) : (
                    from
                  )}
                </p>
              </li>
            );
          })}
        </ul>
      )}
      {parks.length > 0 && (
        <>
          <p>Bãi xe gần đây:</p>
          <ul>
            {parks.map((park) => (
              <li key={`${park.lat},${park.lon}`}>
                <a
                  href={`https://www.google.com/maps/search/?api=1&query=${park.lat},${park.lon}`}
                  target="_blank"
                  rel="noreferrer"
                >
                  {park.name || (park.covered ? "Hầm hoặc nhà xe" : "Bãi xe")}
                </a>
                , cách khoảng {park.metres} m, đi bộ {park.minutes} phút
                {park.fee === true && ", có thu phí"}
                {park.fee === false && ", miễn phí"}
              </li>
            ))}
          </ul>
          <p className="place-muted">
            Theo{" "}
            <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">
              OpenStreetMap
            </a>
            . Bãi có thể đã đầy hoặc thay đổi.
          </p>
        </>
      )}
      {at && (
        <p className="place-links">
          <a href={searchNear("bãi đỗ xe ô tô", at, 16)} target="_blank" rel="noreferrer">
            Tìm bãi đỗ xe ô tô quanh đây trên Google Maps
          </a>
        </p>
      )}
      {canAsk && (
        <button type="button" className="quiet" disabled={asking === "busy"} onClick={ask}>
          {asking === "busy" ? "Đang tìm…" : "Xem quán có chỗ đậu xe hơi không"}
        </button>
      )}
      {asking === "failed" && <p role="alert">Chưa tìm được chỗ đậu xe, thử lại sau.</p>}
    </section>
  );
}
