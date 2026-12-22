"use client";

import { useEffect, useRef, useState } from "react";
import { BOOKING_KINDS, exactPrice, groupBookings, isBooking, isJourney, shortDate, type BookingKind, type Draft, type Extra } from "@/lib/extras";
import { type StayFound } from "@/lib/travelSearch";
import type { Trip } from "@/lib/trip";
import type { Extras } from "@/lib/useExtras";
import BookingForm from "./BookingForm";
import FlightFinder from "./FlightFinder";
import { Icon } from "./icons";
import StayFinder from "./StayFinder";

/** What the tab shows. Kept by the page, because the plan and the map lead here too. */
export type Desk =
  | { at: "list"; open?: string }
  | { at: "form"; start: Draft; id?: string }
  | { at: "stays" }
  | { at: "flights" };

type Props = {
  trip: Trip;
  extras: Extras;
  desk: Desk;
  onDesk: (desk: Desk) => void;
  /** Stays found, for the map; and the one pointed at. */
  onStays: (stays: StayFound[]) => void;
  hotStay: string | null;
  onHotStay: (name: string | null) => void;
  onGoToStop: (id: string) => void;
};

/** "5/1, 23:30 đến 6/1, 02:10" */
function whenOf(item: Extra): string {
  const start = item.start_time ?? "";
  if (item.kind === "stay") {
    return [
      item.start_date && `Nhận phòng ${[item.start_time, shortDate(item.start_date)].filter(Boolean).join(" ngày ")}`,
      item.end_date && `trả phòng ${[item.end_time, shortDate(item.end_date)].filter(Boolean).join(" ngày ")}`,
    ]
      .filter(Boolean)
      .join(", ");
  }
  const end = [item.end_time, item.end_date && item.end_date !== item.start_date && shortDate(item.end_date)].filter(Boolean).join(" ngày ");
  return [start, end && `đến ${end}`].filter(Boolean).join(" ");
}

const routeOf = (item: Extra) => [item.from_place, item.to_place].filter(Boolean).join(" đến ");

function Row({ trip, item, open, onToggle, onEdit, onRemove, onGoToStop }: {
  trip: Trip;
  item: Extra & { kind: BookingKind };
  open: boolean;
  onToggle: () => void;
  onEdit: () => void;
  onRemove: () => Promise<string | null>;
  onGoToStop: (id: string) => void;
}) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const row = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (open) row.current?.scrollIntoView?.({ block: "nearest" });
  }, [open]);
  const stop = trip.days.flatMap((day) => day.activities).find((other) => other.id === item.stop_id);
  const more = [isJourney(item.kind) ? routeOf(item) : undefined, whenOf(item)].filter(Boolean).join(", ");
  return (
    <li ref={row} className={`booking${open ? " is-open" : ""}${item.pending ? " is-pending" : ""}`}>
      <button type="button" className="booking-head" aria-expanded={open} onClick={onToggle}>
        <span className="booking-icon">
          <Icon of={item.kind} />
          <span className="sr-only">{BOOKING_KINDS[item.kind]}</span>
        </span>
        <span className="booking-name">
          <strong>{item.title}</strong>
          {more && <span>{more}</span>}
          {item.pending && <span className="booking-pending">Chưa đặt</span>}
        </span>
        {item.code && <span className="booking-code">{item.code}</span>}
      </button>
      {open && (
        <div className="booking-more">
          <dl>
            {item.address && (
              <div>
                <dt>Địa chỉ</dt>
                <dd>{item.address}</dd>
              </div>
            )}
            {item.amount !== undefined && (
              <div>
                <dt>Giá</dt>
                <dd>
                  {exactPrice(item.amount, item.currency)} {item.per_person ? "mỗi người" : "cả nhóm"}
                </dd>
              </div>
            )}
            {stop && (
              <div>
                <dt>Trong lịch</dt>
                <dd>
                  <button type="button" className="link" onClick={() => onGoToStop(stop.id)}>
                    {stop.location || stop.title}
                  </button>
                </dd>
              </div>
            )}
            {item.note && (
              <div>
                <dt>Ghi chú</dt>
                <dd className="booking-note">{item.note}</dd>
              </div>
            )}
          </dl>
          {problem && (
            <p className="problem" role="alert">
              {problem}
            </p>
          )}
          {asking ? (
            <div className="form-actions" role="group" aria-label={`Xóa ${item.title}?`}>
              <p>Xóa rồi không lấy lại được.</p>
              <button
                type="button"
                className="quiet danger"
                autoFocus
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  setProblem(await onRemove());
                  setBusy(false);
                  setAsking(false);
                }}
              >
                {busy ? "Đang xóa…" : "Xóa hẳn"}
              </button>
              <button type="button" className="quiet" onClick={() => setAsking(false)}>
                Giữ lại
              </button>
            </div>
          ) : (
            <div className="form-actions">
              {item.link && (
                <a className={item.pending ? "solid" : "quiet"} href={item.link} target="_blank" rel="noreferrer">
                  {item.pending ? "Mở trang đặt" : "Mở link"}
                </a>
              )}
              {item.code && (
                <button
                  type="button"
                  className="quiet"
                  onClick={() => navigator.clipboard?.writeText(item.code!).then(() => setCopied(true), () => {})}
                >
                  {copied ? "Đã chép mã" : "Chép mã"}
                </button>
              )}
              <button type="button" className="quiet" onClick={onEdit}>
                Sửa
              </button>
              <button type="button" className="quiet danger" onClick={() => setAsking(true)}>
                Xóa
              </button>
            </div>
          )}
        </div>
      )}
    </li>
  );
}

export default function Bookings({ trip, extras, desk, onDesk, onStays, hotStay, onHotStay, onGoToStop }: Props) {
  const { items, people, add, change, remove } = extras;
  const keep = async (drafts: Draft[]) => {
    const problem = await add(drafts);
    if (!problem) onDesk({ at: "list" });
    return problem;
  };
  const back = () => onDesk({ at: "list" });

  if (desk.at === "form") {
    const { id, start } = desk;
    return (
      <BookingForm
        trip={trip}
        start={start}
        editing={id !== undefined}
        onCancel={() => onDesk({ at: "list", open: id })}
        onSave={async (draft) => {
          if (id === undefined) return keep([draft]);
          const problem = await change({ ...draft, id });
          if (!problem) onDesk({ at: "list", open: id });
          return problem;
        }}
      />
    );
  }
  if (desk.at === "stays") {
    return <StayFinder trip={trip} people={people} onKeep={(draft) => keep([draft])} onBack={back} onFound={onStays} hot={hotStay} onHot={onHotStay} />;
  }
  if (desk.at === "flights") return <FlightFinder trip={trip} people={people} onKeep={keep} onBack={back} />;

  const groups = groupBookings(trip, items);
  return (
    <div className="desk">
      {groups.length === 0 && (
        <p className="desk-empty">Vé máy bay, khách sạn, bàn ăn đã đặt để chung một chỗ, lúc đi khỏi lục lại email.</p>
      )}
      <div className="desk-ways">
        <button type="button" onClick={() => onDesk({ at: "stays" })}>
          <Icon of="stay" />
          Tìm chỗ ở
        </button>
        <button type="button" onClick={() => onDesk({ at: "flights" })}>
          <Icon of="flight" />
          Tìm vé máy bay
        </button>
        <button type="button" className="is-own" onClick={() => onDesk({ at: "form", start: { kind: "stay", title: "" } })}>
          Đã đặt rồi, tự ghi vào
        </button>
      </div>
      {groups.map((group) => (
        <section key={group.key} style={{ "--day": group.color } as React.CSSProperties}>
          <h2 className={group.color ? "has-day" : undefined}>
            {group.title}
            {group.note && <span>{group.note}</span>}
          </h2>
          <ul>
            {group.items.filter(isBooking).map((item) => (
              <Row
                key={item.id}
                trip={trip}
                item={item}
                open={desk.open === item.id}
                onToggle={() => onDesk({ at: "list", open: desk.open === item.id ? undefined : item.id })}
                onEdit={() => onDesk({ at: "form", start: item, id: item.id })}
                onRemove={() => remove(item.id)}
                onGoToStop={onGoToStop}
              />
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
