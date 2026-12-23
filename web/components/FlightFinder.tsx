"use client";

import { useState } from "react";
import { AIRPORTS, airportNear, COUNTRIES } from "@/lib/airports";
import { dateOfDay, exactPrice, shortDate, type Draft } from "@/lib/extras";
import { findFlights, flightDrafts, flightPages, formatMinutes, type FlightFound, type FlightQuery } from "@/lib/travelSearch";
import { httpsUrl, type Trip } from "@/lib/trip";
import { useResultsInView } from "@/lib/useResultsInView";

const HOME = "home-airport";

function homeAirport(): string {
  try {
    const kept = localStorage.getItem(HOME);
    if (AIRPORTS.some(({ code }) => code === kept)) return kept!;
  } catch {
    // Asked again each time then.
  }
  return "SGN";
}

function AirportSelect({ label, value, onChange }: { label: string; value: string; onChange: (code: string) => void }) {
  const option = ({ code, city }: { code: string; city: string }) => (
    <option key={code} value={code}>
      {code} {city}
    </option>
  );
  return (
    <label>
      {label}
      <select required value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">Chọn sân bay</option>
        <optgroup label="Việt Nam">{AIRPORTS.filter(({ abroad }) => !abroad).map(option)}</optgroup>
        {COUNTRIES.map((country) => (
          <optgroup key={country} label={country}>
            {AIRPORTS.filter(({ abroad }) => abroad === country).map(option)}
          </optgroup>
        ))}
      </select>
    </label>
  );
}

function Flight({ flight, both, action, busy, onChoose }: {
  flight: FlightFound;
  /** The price is for both ways. */
  both: boolean;
  action: string;
  busy: boolean;
  onChoose: () => void;
}) {
  const logo = httpsUrl(flight.logo);
  const later = flight.end_date !== flight.start_date;
  return (
    <li className="flight">
      <div className="flight-way">
        <p>
          <b>{flight.start_time}</b>
          {flight.from_place}
        </p>
        <p className="flight-line">
          <span>{[flight.minutes && formatMinutes(flight.minutes), flight.via.length ? `ghé ${flight.via.join(", ")}` : "bay thẳng"].filter(Boolean).join(", ")}</span>
        </p>
        <p>
          <b>{flight.end_time}</b>
          {flight.to_place}
          {later && <small> ngày {shortDate(flight.end_date)}</small>}
        </p>
      </div>
      <div className="flight-end">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {logo && <img src={logo} alt="" width={28} height={28} referrerPolicy="no-referrer" loading="lazy" />}
        <p>
          {flight.airlines.join(", ")}
          <span className="place-muted">{flight.numbers.join(", ")}</span>
        </p>
        <p className="found-price">
          {flight.price !== undefined ? <b>{exactPrice(flight.price, flight.currency)}</b> : "Chưa có giá"}
          {flight.price !== undefined && <small>{both ? "khứ hồi" : "một chiều"}, cả nhóm</small>}
        </p>
        <button type="button" className="solid" disabled={busy} onClick={onChoose} aria-label={`${action}: ${flight.numbers.join(", ")}, ${flight.start_time}`}>
          {action}
        </button>
      </div>
    </li>
  );
}

type Props = {
  trip: Trip;
  people: number;
  onKeep: (drafts: Draft[]) => Promise<string | null>;
  /** To write down by hand what was booked elsewhere. */
  onWrite: (start: Draft) => void;
  onBack: () => void;
};

export default function FlightFinder({ trip, people, onKeep, onWrite, onBack }: Props) {
  const [query, setQuery] = useState<FlightQuery>(() => {
    const arrival = airportNear(trip)?.code ?? "";
    const home = homeAirport();
    return {
      departure: home === arrival ? (arrival === "HAN" ? "SGN" : "HAN") : home,
      arrival,
      leave: dateOfDay(trip, 1) ?? "",
      back: dateOfDay(trip, Math.max(1, trip.days.length)) ?? null,
      people: Math.min(people, 9),
    };
  });
  const [found, setFound] = useState<{ query: FlightQuery; flights: FlightFound[]; there?: FlightFound } | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const results = useResultsInView<HTMLDivElement>(found);
  const change = (more: Partial<FlightQuery>) => setQuery((old) => ({ ...old, ...more }));

  const search = async (wanted: FlightQuery, there?: FlightFound) => {
    setBusy(true);
    setProblem(null);
    const answer = await findFlights(trip.id, wanted, there?.token);
    setBusy(false);
    if (answer.ok) setFound({ query: wanted, flights: answer.body.flights, there });
    else setProblem(answer.message);
  };
  const keep = async (there: FlightFound, back?: FlightFound) => {
    setBusy(true);
    setProblem(await onKeep(flightDrafts(there, back)));
    setBusy(false);
  };
  const choose = (flight: FlightFound) => {
    if (found?.there) return keep(found.there, flight);
    if (found?.query.back && flight.token) return search(found.query, flight);
    return keep(flight);
  };

  const rememberHome = () => {
    try {
      localStorage.setItem(HOME, query.departure);
    } catch {
      // Then it is only not remembered.
    }
  };

  const pages = flightPages(query);
  const both = Boolean(found?.query.back);
  const choosingBack = Boolean(found?.there);
  return (
    <div className="desk finder">
      <button type="button" className="link" onClick={onBack}>
        Về danh sách đặt chỗ
      </button>
      <h2>Tìm vé máy bay</h2>
      <form className="form" onSubmit={(event) => event.preventDefault()}>
        <AirportSelect label="Bay từ" value={query.departure} onChange={(departure) => change({ departure })} />
        <AirportSelect label="Đến" value={query.arrival} onChange={(arrival) => change({ arrival })} />
        <label>
          Ngày đi
          <input type="date" required value={query.leave} onChange={(event) => change({ leave: event.target.value })} />
        </label>
        <label>
          Ngày về
          <input
            type="date"
            required={query.back !== null}
            disabled={query.back === null}
            min={query.leave}
            value={query.back ?? ""}
            onChange={(event) => change({ back: event.target.value })}
          />
        </label>
        <label>
          Số người
          <input type="number" inputMode="numeric" required min={1} max={9} value={query.people || ""} onChange={(event) => change({ people: Number(event.target.value) })} />
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={query.back === null}
            onChange={(event) => change({ back: event.target.checked ? null : (dateOfDay(trip, trip.days.length) ?? query.leave) })}
          />
          Chỉ bay một chiều
        </label>
        {pages && (
          <div className="form-actions wide">
            <a className="solid" href={pages.google} target="_blank" rel="noreferrer" onClick={rememberHome}>
              Google Flights
            </a>
            <a className="quiet" href={pages.traveloka} target="_blank" rel="noreferrer" onClick={rememberHome}>
              Traveloka
            </a>
          </div>
        )}
        <p className="place-muted wide">
          {pages ? "Mở sẵn chặng bay với ngày bạn chọn." : "Chọn đủ hai sân bay và ngày để mở trang tìm vé."}
          {pages && query.people !== 1 && " Google Flights luôn để 1 người, bạn sửa lại ở đó."}
        </p>
        <div className="form-actions wide">
          <button
            type="button"
            className="quiet"
            onClick={() =>
              onWrite({ kind: "flight", title: "", from_place: query.departure, to_place: query.arrival, start_date: query.leave || undefined })
            }
          >
            Đặt xong, ghi vào chuyến
          </button>
          <button
            type="button"
            className="quiet"
            disabled={busy}
            onClick={(event) => {
              if (!event.currentTarget.form?.reportValidity()) return;
              rememberHome();
              search(query);
            }}
          >
            {busy && !found ? "Đang tìm…" : "Xem giá ngay trong app"}
          </button>
        </div>
      </form>
      <div role="status" ref={results}>
        {busy && <p className="place-muted">{choosingBack || found ? "Đang làm…" : "Đang hỏi giá trên Google, mất khoảng 10 giây…"}</p>}
        {!busy && found?.flights.length === 0 && (
          <p className="place-muted">Không thấy chuyến nào. Bạn thử ngày khác, hoặc sân bay khác gần đó nhé.</p>
        )}
      </div>
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
      {found?.there && (
        <div className="flight-chosen">
          <p>
            Chiều đi: <b>{found.there.numbers.join(", ")}</b>, {found.there.start_time} ngày {shortDate(found.there.start_date)}
          </p>
          <button type="button" className="link" disabled={busy} onClick={() => search(found.query)}>
            Chọn lại
          </button>
        </div>
      )}
      {found && found.flights.length > 0 && (
        <>
          <h3 className="found-title">{choosingBack ? "Chọn chuyến về" : both ? "Chọn chuyến đi trước" : "Chọn chuyến bay"}</h3>
          <ul className="found">
            {found.flights.map((flight) => (
              <Flight
                key={`${flight.numbers.join()} ${flight.start_time}`}
                flight={flight}
                both={both}
                busy={busy}
                action={both && !choosingBack && flight.token ? "Chọn" : "Đưa vào chuyến"}
                onChoose={() => choose(flight)}
              />
            ))}
          </ul>
          <p className="place-muted">Giá từ Google Flights, có thể đổi khi bạn đặt. App chỉ ghi lại, bạn mua vé trên trang của hãng hoặc đại lý.</p>
        </>
      )}
    </div>
  );
}
