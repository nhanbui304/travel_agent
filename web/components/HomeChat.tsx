"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState, type CSSProperties, type SubmitEvent } from "react";
import { findCity } from "@/lib/cities";
import { quotaText, type CityChoice, type Quota } from "@/lib/jobs";
import type { Me } from "@/lib/supabase/session";
import {
  formatFlightTimes,
  formatStartDate,
  nextMonday,
  paceLabel,
  PACES,
  thisWeekend,
  TRANSPORT_HINT,
  transportLabel,
  TRANSPORTS,
  type TripDraft,
} from "@/lib/tripDraft";

export type ChatEntry = {
  id: number;
  who: "mine" | "theirs";
  text: string;
  cities?: CityChoice | null;
};

const SAMPLES = ["Đi Hà Giang 4 ngày", "Quy Nhơn cuối tuần này"] as const;
const PLACE_PICKS = ["Đà Lạt", "Đà Nẵng", "Bangkok", "Tokyo"] as const;
const DAY_PICKS = [2, 3, 4, 5, 7, 10] as const;

type RowKey = "destination" | "num_days" | "start_date" | "transport" | "pace" | "flights";

type CardProps = {
  draft: TripDraft;
  today: string;
  me: Me | null | undefined;
  busy: boolean;
  problem: string | null;
  serverCities: CityChoice | null;
  ownKeys: boolean;
  quota: Quota | null;
  onPatch: (patch: Partial<TripDraft>) => void;
  onLaunch: (mode: "plan" | "empty") => void;
  onChooseServerCity: (city: string, country: string) => void;
};

function SummaryCard({
  draft,
  today,
  me,
  busy,
  problem,
  serverCities,
  ownKeys,
  quota,
  onPatch,
  onLaunch,
  onChooseServerCity,
}: CardProps) {
  const [open, setOpen] = useState<RowKey | null>(null);
  const rowRefs = useRef<Partial<Record<RowKey, HTMLButtonElement | null>>>({});
  const editRef = useRef<HTMLDivElement>(null);

  const closeToRow = (key: RowKey) => {
    setOpen(null);
    rowRefs.current[key]?.focus({ preventScroll: true });
  };

  const toggle = (key: RowKey) => {
    setOpen((current) => (current === key ? null : key));
  };

  useEffect(() => {
    if (open) editRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [open]);

  const showFlights = Boolean(draft.arrive_time || draft.leave_time || open === "flights");
  const title = [draft.destination || "Chuyến đi", draft.num_days ? `${draft.num_days} ngày` : ""].filter(Boolean).join(" ");

  const setPlace = (value: string, close: boolean) => {
    const city = findCity(value);
    onPatch({ destination: value, country: city ? (city.country ?? "VN") : null });
    if (close) closeToRow("destination");
  };

  return (
    <div className="draft-card">
      <p className="draft-name">{title}</p>

      <button
        ref={(el) => { rowRefs.current.destination = el; }}
        type="button"
        className="draft-row"
        aria-expanded={open === "destination"}
        onClick={() => toggle("destination")}
      >
        <span>Nơi đến</span>
        <b>{draft.destination || "Chưa chọn"}</b>
        <i>{open === "destination" ? "Đóng" : "Đổi"}</i>
      </button>
      {open === "destination" && (
        <div ref={editRef} className="choices edit" style={{ "--n": 4, "--m": 2 } as CSSProperties}>
          <label className="edit-wide">
            <span className="sr-only">Nhập nơi đến</span>
            <input
              type="text"
              maxLength={100}
              placeholder="Tên thành phố hoặc nước"
              value={draft.destination}
              onChange={(event) => setPlace(event.target.value, false)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  closeToRow("destination");
                }
              }}
            />
          </label>
          {PLACE_PICKS.map((city) => (
            <button
              key={city}
              type="button"
              className="quiet"
              aria-pressed={draft.destination === city}
              onClick={() => setPlace(city, true)}
            >
              {city}
            </button>
          ))}
        </div>
      )}

      <button
        ref={(el) => { rowRefs.current.num_days = el; }}
        type="button"
        className="draft-row"
        aria-expanded={open === "num_days"}
        onClick={() => toggle("num_days")}
      >
        <span>Số ngày</span>
        <b>{draft.num_days ? `${draft.num_days} ngày` : "Chưa chọn"}</b>
        <i>{open === "num_days" ? "Đóng" : "Đổi"}</i>
      </button>
      {open === "num_days" && (
        <div ref={editRef} className="choices edit" style={{ "--n": 6, "--m": 3 } as CSSProperties}>
          {DAY_PICKS.map((days) => (
            <button
              key={days}
              type="button"
              className="quiet"
              aria-pressed={draft.num_days === days}
              onClick={() => {
                onPatch({ num_days: days });
                closeToRow("num_days");
              }}
            >
              {days} ngày
            </button>
          ))}
          <label className="edit-wide">
            <span className="sr-only">Số ngày khác</span>
            <input
              type="number"
              inputMode="numeric"
              min={1}
              max={14}
              placeholder="Số ngày khác (1–14)"
              value={draft.num_days ?? ""}
              onChange={(event) => {
                const raw = event.target.value;
                if (!raw) return onPatch({ num_days: null });
                const n = Number(raw);
                if (Number.isInteger(n) && n >= 1 && n <= 14) onPatch({ num_days: n });
              }}
            />
          </label>
        </div>
      )}

      <button
        ref={(el) => { rowRefs.current.start_date = el; }}
        type="button"
        className="draft-row"
        aria-expanded={open === "start_date"}
        onClick={() => toggle("start_date")}
      >
        <span>Ngày đi</span>
        <b>{formatStartDate(draft.start_date)}</b>
        <i>{open === "start_date" ? "Đóng" : "Đổi"}</i>
      </button>
      {open === "start_date" && (
        <div ref={editRef} className="choices edit" style={{ "--n": 3, "--m": 2 } as CSSProperties}>
          {[
            ["Cuối tuần này", thisWeekend(today)],
            ["Tuần sau", nextMonday(today)],
          ].map(([label, iso]) => (
            <button
              key={label}
              type="button"
              className="quiet"
              aria-pressed={draft.start_date === iso}
              onClick={() => {
                onPatch({ start_date: iso });
                closeToRow("start_date");
              }}
            >
              {label}
            </button>
          ))}
          <label>
            <span className="sr-only">Ngày khác</span>
            <input
              type="date"
              min={today}
              value={draft.start_date ?? today}
              onChange={(event) => {
                // Keep open while typing date segments (e.g. partial years like 0002) with the keyboard.
                if (event.target.value) onPatch({ start_date: event.target.value });
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  closeToRow("start_date");
                }
              }}
            />
          </label>
        </div>
      )}

      <button
        ref={(el) => { rowRefs.current.transport = el; }}
        type="button"
        className="draft-row"
        aria-expanded={open === "transport"}
        onClick={() => toggle("transport")}
      >
        <span>Đi bằng</span>
        <b>{transportLabel(draft.transport)}</b>
        <i>{open === "transport" ? "Đóng" : "Đổi"}</i>
      </button>
      {open === "transport" && (
        <div ref={editRef} className="choices edit" style={{ "--n": 4, "--m": 2 } as CSSProperties}>
          {TRANSPORTS.map((item) => (
            <button
              key={item.label}
              type="button"
              className="quiet"
              aria-pressed={(draft.transport ?? "") === item.value}
              onClick={() => {
                onPatch({ transport: item.value || null });
                closeToRow("transport");
              }}
            >
              {item.label}
            </button>
          ))}
          <p>{TRANSPORT_HINT}</p>
        </div>
      )}

      <button
        ref={(el) => { rowRefs.current.pace = el; }}
        type="button"
        className="draft-row"
        aria-expanded={open === "pace"}
        onClick={() => toggle("pace")}
      >
        <span>Nhịp đi</span>
        <b>{paceLabel(draft.pace)}</b>
        <i>{open === "pace" ? "Đóng" : "Đổi"}</i>
      </button>
      {open === "pace" && (
        <div ref={editRef} className="choices edit" style={{ "--n": 3, "--m": 3 } as CSSProperties}>
          {PACES.map((item) => (
            <button
              key={item.value}
              type="button"
              className="quiet"
              aria-pressed={draft.pace === item.value}
              onClick={() => {
                onPatch({ pace: item.value });
                closeToRow("pace");
              }}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}

      {showFlights && (
        <>
          <button
            ref={(el) => { rowRefs.current.flights = el; }}
            type="button"
            className="draft-row"
            aria-expanded={open === "flights"}
            onClick={() => toggle("flights")}
          >
            <span>Giờ bay</span>
            <b>{formatFlightTimes(draft.arrive_time, draft.leave_time)}</b>
            <i>{open === "flights" ? "Đóng" : "Đổi"}</i>
          </button>
          {open === "flights" && (
            <div ref={editRef} className="choices edit edit-flights" style={{ "--n": 2, "--m": 2 } as CSSProperties}>
              <label>
                <span>Hạ cánh lúc</span>
                <input
                  type="time"
                  value={draft.arrive_time ?? ""}
                  onChange={(event) => onPatch({ arrive_time: event.target.value || null })}
                />
              </label>
              <label>
                <span>Bay về lúc</span>
                <input
                  type="time"
                  value={draft.leave_time ?? ""}
                  onChange={(event) => onPatch({ leave_time: event.target.value || null })}
                />
              </label>
            </div>
          )}
        </>
      )}

      {serverCities && (
        <div className="draft-cities" role="status">
          <p>{serverCities.country} rộng quá cho một chuyến. Bạn muốn đi đâu?</p>
          <div className="choices">
            {serverCities.choose.map((city) => (
              <button key={city} type="button" className="quiet" onClick={() => onChooseServerCity(city, serverCities.country)}>
                {city}
              </button>
            ))}
          </div>
        </div>
      )}

      {problem && (
        <p className="problem draft-problem" role="alert">
          {problem}
        </p>
      )}

      <div className="go">
        <button type="button" className="solid" disabled={busy || me === undefined} onClick={() => onLaunch("plan")}>
          {me === null ? "Đăng nhập để lập lịch" : busy ? "Đang gửi…" : "Lập lịch"}
        </button>
        <button type="button" className="quiet" disabled={busy || me === undefined} onClick={() => onLaunch("empty")}>
          Tự xếp lịch
        </button>
      </div>
      <p className="hint">Lập lịch mất 1 đến 2 phút. Tự xếp thì có ngay chuyến trống, cần gì nhờ trợ lý.</p>
      {(ownKeys || quota) && (
        <p className="hint">
          {ownKeys ? "Đang dùng key riêng, không tính lượt." : quota && quotaText(quota)}{" "}
          <Link href="/keys">{ownKeys ? "Đổi key" : "Dùng key riêng"}</Link>
        </p>
      )}
    </div>
  );
}

type Props = {
  draft: TripDraft;
  today: string;
  me: Me | null | undefined;
  entries: ChatEntry[];
  /** Non-null while waiting for POST /api/trip-draft. Empty string when restoring without a new user bubble. */
  pending: string | null;
  /** The entry id that currently carries the summary card. Only one card is ever shown. */
  cardAt: number | null;
  chatProblem: string | null;
  text: string;
  onText: (value: string) => void;
  onSend: (text: string) => void;
  onChooseChatCity: (city: string, country: string) => void;
  onPatch: (patch: Partial<TripDraft>) => void;
  busy: boolean;
  planProblem: string | null;
  serverCities: CityChoice | null;
  ownKeys: boolean;
  quota: Quota | null;
  onLaunch: (mode: "plan" | "empty") => void;
  onChooseServerCity: (city: string, country: string) => void;
};

export default function HomeChat({
  draft,
  today,
  me,
  entries,
  pending,
  cardAt,
  chatProblem,
  text,
  onText,
  onSend,
  onChooseChatCity,
  onPatch,
  busy,
  planProblem,
  serverCities,
  ownKeys,
  quota,
  onLaunch,
  onChooseServerCity,
}: Props) {
  const inputId = useId();
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const askRef = useRef<HTMLFormElement>(null);
  const waiting = pending !== null;
  const talking = entries.length > 0 || waiting;

  // Keep the latest message visible when the conversation grows.
  useEffect(() => {
    const log = logRef.current;
    if (!log || (!entries.length && pending === null)) return;
    log.scrollTop = log.scrollHeight;
  }, [entries, pending, cardAt]);

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (waiting) return;
    const message = text.trim();
    if (!message) return;
    onSend(message);
    inputRef.current?.focus({ preventScroll: true });
  };

  const latestCitiesId = !waiting ? [...entries].reverse().find((item) => item.who === "theirs")?.id : null;

  return (
    <>
      <div
        ref={logRef}
        className={`log${entries.length || waiting ? "" : " is-empty"}`}
        role="log"
        aria-live="polite"
        aria-label="Trò chuyện với trợ lý"
        aria-busy={waiting}
      >
        {entries.map((entry) => (
          <div key={entry.id} className={entry.who}>
            {entry.text && <p>{entry.text}</p>}
            {entry.who === "theirs" && entry.id === latestCitiesId && entry.cities && (
              <div className="choices">
                {entry.cities.choose.map((city) => (
                  <button
                    key={city}
                    type="button"
                    className="quiet"
                    disabled={waiting}
                    onClick={() => {
                      onChooseChatCity(city, entry.cities!.country);
                      inputRef.current?.focus({ preventScroll: true });
                    }}
                  >
                    {city}
                  </button>
                ))}
              </div>
            )}
            {entry.who === "theirs" && entry.id === cardAt && (
              <SummaryCard
                draft={draft}
                today={today}
                me={me}
                busy={busy}
                problem={planProblem}
                serverCities={serverCities}
                ownKeys={ownKeys}
                quota={quota}
                onPatch={onPatch}
                onLaunch={onLaunch}
                onChooseServerCity={onChooseServerCity}
              />
            )}
          </div>
        ))}
        {pending !== null && (
          <>
            {pending && (
              <div className="mine">
                <p>{pending}</p>
              </div>
            )}
            <div className="theirs waiting">
              <span className="dots" aria-hidden="true">
                <i />
                <i />
                <i />
              </span>
              <span className="sr-only">Đang đọc…</span>
            </div>
          </>
        )}
      </div>

      {chatProblem && (
        <p className="problem chat-problem" role="alert">
          {chatProblem}
        </p>
      )}

      <form ref={askRef} className="ask" onSubmit={submit}>
        <label className="sr-only" htmlFor={inputId}>
          Bạn muốn đi đâu, mấy ngày?
        </label>
        <textarea
          ref={inputRef}
          id={inputId}
          rows={1}
          maxLength={500}
          placeholder={talking ? "Viết thêm, ví dụ: 4 ngày" : "Đi Đà Lạt 5 ngày"}
          value={text}
          onChange={(event) => onText(event.target.value)}
          onKeyDown={(event) => {
            // While typing Vietnamese (Telex/VNI), Enter belongs to the input method.
            if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing || event.keyCode === 229) return;
            event.preventDefault();
            event.currentTarget.form?.requestSubmit();
          }}
        />
        <button type="submit" className="solid" disabled={waiting || !text.trim()}>
          Gửi
        </button>
      </form>

      {!talking && (
        <div className="examples">
          <span>Ví dụ:</span>
          {SAMPLES.map((sample) => (
            <button
              key={sample}
              type="button"
              onClick={() => {
                onText(sample);
                inputRef.current?.focus();
              }}
            >
              {sample}
            </button>
          ))}
        </div>
      )}
    </>
  );
}
