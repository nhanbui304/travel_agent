"use client";

import { useState } from "react";
import { BOOKING_KINDS, canLink, dateOfDay, dayOfDate, exactPrice, isJourney, type BookingKind, type Draft } from "@/lib/extras";
import { placeName, type Trip } from "@/lib/trip";
import { Icon } from "./icons";

type Props = {
  trip: Trip;
  /** What to start with; an existing booking when `editing`. */
  start: Draft;
  editing: boolean;
  /** Answers with a problem, or null once it is saved. */
  onSave: (draft: Draft) => Promise<string | null>;
  onCancel: () => void;
};

type Text = "title" | "from_place" | "to_place" | "address" | "start_date" | "start_time" | "end_date" | "end_time" | "code" | "link" | "note" | "stop_id";
const TEXTS: Text[] = ["title", "from_place", "to_place", "address", "start_date", "start_time", "end_date", "end_time", "code", "link", "note", "stop_id"];

const EXAMPLE: Record<BookingKind, string> = {
  flight: "VN 655",
  ride: "Tàu SE3, xe Phương Trang",
  stay: "Tên khách sạn, homestay",
  meal: "Tên quán",
  ticket: "Vé Vinpearl, show diễn",
  other: "Thuê xe máy, sim du lịch",
};

/** Only the fields that this kind of booking has. */
export function cleanDraft(kind: BookingKind, texts: Record<Text, string>, price: string, more: Pick<Draft, "currency" | "per_person" | "pending" | "lat" | "lon">): Draft {
  const wanted = TEXTS.filter((name) =>
    name === "from_place" || name === "to_place" ? isJourney(kind) : name === "address" ? !isJourney(kind) : name === "stop_id" ? canLink(kind) : true,
  );
  const draft: Draft = { kind, title: "" };
  for (const name of wanted) if (texts[name].trim()) draft[name] = texts[name].trim();
  if (draft.link && !/^https?:\/\//i.test(draft.link)) draft.link = `https://${draft.link}`;
  if (price !== "") Object.assign(draft, { amount: Number(price), currency: more.currency ?? "VND", ...(more.per_person && { per_person: true }) });
  if (more.pending) draft.pending = true;
  if (kind === "stay" && more.lat !== undefined && more.lon !== undefined) Object.assign(draft, { lat: more.lat, lon: more.lon });
  return draft;
}

export default function BookingForm({ trip, start, editing, onSave, onCancel }: Props) {
  const [kind, setKind] = useState(start.kind as BookingKind);
  const [texts, setTexts] = useState(() => Object.fromEntries(TEXTS.map((name) => [name, start[name] ?? ""])) as Record<Text, string>);
  const [price, setPrice] = useState(start.amount === undefined ? "" : String(start.amount));
  const [currency, setCurrency] = useState(start.currency ?? trip.money.currency);
  const [perPerson, setPerPerson] = useState(start.per_person ?? false);
  const [pending, setPending] = useState(start.pending ?? false);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const text = (name: Text, max = 200) => ({
    value: texts[name],
    maxLength: max,
    onChange: (event: { target: { value: string } }) => {
      const { value } = event.target;
      setTexts((all) => ({ ...all, [name]: value }));
    },
  });
  const stay = kind === "stay";
  const journey = isJourney(kind);
  const day = dayOfDate(trip, texts.start_date);
  // The stops of the chosen day, or all of them while no day is chosen.
  const days = trip.days.filter((other) => (day ? other.day_number === day : !texts.start_date) && other.activities.length > 0);
  const linked = trip.days.find((other) => other.activities.some((stop) => stop.id === texts.stop_id));
  const shown = linked && !days.includes(linked) ? [...days, linked] : days;

  const chooseStop = (id: string) => {
    const home = trip.days.find((other) => other.activities.some((stop) => stop.id === id));
    const stop = home?.activities.find((other) => other.id === id);
    setTexts((all) => ({
      ...all,
      stop_id: id,
      title: all.title || (stop ? placeName(stop) : ""),
      start_date: all.start_date || (home && dateOfDay(trip, home.day_number)) || "",
      start_time: all.start_time || stop?.start_time || "",
    }));
  };

  return (
    <form
      className="form booking-form"
      onSubmit={async (event) => {
        event.preventDefault();
        setBusy(true);
        setProblem(null);
        const failed = await onSave(cleanDraft(kind, texts, price, { currency, per_person: perPerson, pending, lat: start.lat, lon: start.lon }));
        setBusy(false);
        setProblem(failed);
      }}
    >
      <h2 className="wide">{editing ? "Sửa đặt chỗ" : "Thêm đặt chỗ"}</h2>
      <fieldset className="wide kinds">
        <legend>Loại</legend>
        {(Object.keys(BOOKING_KINDS) as BookingKind[]).map((key) => (
          <label key={key}>
            <input type="radio" name="kind" value={key} checked={kind === key} onChange={() => setKind(key)} />
            <Icon of={key} />
            {BOOKING_KINDS[key]}
          </label>
        ))}
      </fieldset>
      <label className="wide">
        {kind === "flight" ? "Số hiệu chuyến bay" : "Tên"}
        <input required pattern=".*\S.*" placeholder={EXAMPLE[kind]} autoFocus={!editing && !start.title} {...text("title")} />
      </label>
      {journey && (
        <>
          <label>
            Đi từ
            <input {...text("from_place")} />
          </label>
          <label>
            Đến
            <input {...text("to_place")} />
          </label>
        </>
      )}
      <label>
        {stay ? "Nhận phòng" : journey ? "Ngày đi" : "Ngày"}
        <input type="date" {...text("start_date")} />
      </label>
      <label>
        {stay ? "Từ lúc" : journey ? "Giờ đi" : "Giờ"}
        <input type="time" {...text("start_time")} />
      </label>
      <label>
        {stay ? "Trả phòng" : journey ? "Ngày đến" : "Đến ngày"}
        <input type="date" min={texts.start_date || undefined} {...text("end_date")} />
      </label>
      <label>
        {stay ? "Trước" : journey ? "Giờ đến" : "Đến giờ"}
        <input type="time" {...text("end_time")} />
      </label>
      {journey && <p className="place-muted wide">Ghi giờ địa phương như in trên vé. Đến cùng ngày thì bỏ trống ngày đến.</p>}
      {canLink(kind) && shown.length > 0 && (
        <label className="wide">
          Cho điểm nào trong lịch
          <select value={texts.stop_id} onChange={(event) => chooseStop(event.target.value)}>
            <option value="">Không gắn với điểm nào</option>
            {shown.map((other) => (
              <optgroup key={other.day_number} label={`Ngày ${other.day_number}`}>
                {other.activities.map((stop) => (
                  <option key={stop.id} value={stop.id}>
                    {[stop.start_time, placeName(stop)].filter(Boolean).join(" ")}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>
      )}
      <label>
        Giá
        <input
          type="number"
          inputMode="decimal"
          min={0}
          max={1_000_000_000}
          step="any"
          value={price}
          onChange={(event) => setPrice(event.target.value)}
        />
      </label>
      <label>
        Giá này cho
        <select value={perPerson ? "one" : "all"} onChange={(event) => setPerPerson(event.target.value === "one")}>
          <option value="all">Cả nhóm</option>
          <option value="one">Mỗi người</option>
        </select>
      </label>
      {trip.money.currency !== "VND" && (
        <label>
          Loại tiền
          <select value={currency} onChange={(event) => setCurrency(event.target.value)}>
            <option value={trip.money.currency}>{trip.money.currency}</option>
            <option value="VND">VND</option>
          </select>
        </label>
      )}
      {Number(price) >= 1000 && <p className="place-muted wide">{exactPrice(Number(price), currency)}</p>}
      <label className={trip.money.currency === "VND" ? "wide" : undefined}>
        Mã đặt chỗ
        <input autoComplete="off" {...text("code", 60)} />
      </label>
      {!journey && (
        <label className="wide">
          Địa chỉ
          <input {...text("address")} />
        </label>
      )}
      <label className="wide">
        Link vé hoặc trang đặt
        <input inputMode="url" placeholder="booking.com/…" {...text("link", 900)} />
      </label>
      <label className="wide">
        Ghi chú
        <textarea rows={2} {...text("note", 2000)} />
      </label>
      <p className="place-muted wide">Ai sửa được chuyến này cũng thấy. Đừng ghi số thẻ hay số hộ chiếu ở đây.</p>
      <label className="check wide">
        <input type="checkbox" checked={pending} onChange={(event) => setPending(event.target.checked)} />
        Mới dự định, chưa đặt
      </label>
      {problem && (
        <p className="problem wide" role="alert">
          {problem}
        </p>
      )}
      <div className="form-actions wide">
        <button type="submit" className="solid" disabled={busy}>
          {busy ? "Đang lưu…" : "Lưu"}
        </button>
        <button type="button" className="quiet" onClick={onCancel}>
          Hủy
        </button>
      </div>
    </form>
  );
}
