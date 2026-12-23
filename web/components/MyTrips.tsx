"use client";

import "@/app/home.css";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { findCity, type City } from "@/lib/cities";
import { deleteTrip, listJobs, listTrips, tripNames, type Job, type TripSummary } from "@/lib/jobs";
import { useMe } from "@/lib/supabase/useMe";
import { isNarrow } from "@/lib/useSheet";
import CountryMap from "./CountryMap";
import { Mark } from "./icons";
import Scene from "./Scene";
import SignInButton from "./SignInButton";

const dateOf = (iso: string) => {
  const [year, month, day] = iso.split("-").map(Number);
  return day ? `${day}/${month}/${year}` : null;
};

const two = (n: number) => String(n).padStart(2, "0");
const madeAt = (iso: string) => {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return null;
  return `${two(at.getHours())}:${two(at.getMinutes())} ngày ${at.getDate()}/${at.getMonth() + 1}/${at.getFullYear()}`;
};

type RowProps = { trip: TripSummary; name: string; onHot: (city: City | null) => void; onDelete?: () => void };

function TripRow({ trip, name, onHot, onDelete }: RowProps) {
  const start = dateOf(trip.start_date);
  const made = madeAt(trip.created_at);
  const point = () => onHot(findCity(trip.destination));
  return (
    <li onMouseEnter={point} onMouseLeave={() => onHot(null)} onFocus={point} onBlur={() => onHot(null)}>
      <Link href={`/trip/${trip.id}`} className={trip.owner ? "is-meal" : undefined}>
        <span className="plate" aria-hidden="true">
          {trip.num_days}
        </span>
        <strong>{name}</strong>
        <span className="row-more">{[`${trip.num_days} ngày`, start && `đi ${start}`].filter(Boolean).join(", ")}</span>
        {made && <span className="row-more">Tạo lúc {made}</span>}
        {trip.owner && (
          <span className="row-more">
            {trip.owner} mời bạn {trip.role === "edit" ? "cùng sửa" : "xem"}
          </span>
        )}
      </Link>
      {onDelete && (
        <button
          type="button"
          className="row-delete"
          aria-label={`Xóa chuyến ${name}${start ? ` đi ${start}` : ""}`}
          onClick={onDelete}
        >
          Xóa
        </button>
      )}
    </li>
  );
}

type DeleteProps = { trip: TripSummary; name: string; onClose: () => void; onDeleted: () => void };

function DeleteDialog({ trip, name, onClose, onDeleted }: DeleteProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => dialog.current?.showModal(), []);
  const remove = async () => {
    setBusy(true);
    setProblem(null);
    const answer = await deleteTrip(trip.id);
    // Already gone is just as good.
    if (answer.ok || answer.status === 404) {
      // Closed first: nothing else on the page can take the focus while it is open.
      dialog.current?.close();
      return onDeleted();
    }
    setProblem(answer.message);
    setBusy(false);
  };
  return (
    <dialog ref={dialog} className="share" aria-labelledby="delete-title" onClose={onClose}>
      <h2 id="delete-title">Xóa chuyến {name}?</h2>
      <p>Người được chia sẻ cũng không mở được nữa. Xóa rồi thì không lấy lại được.</p>
      {problem && (
        <p className="share-problem" role="alert">
          {problem}
        </p>
      )}
      <div className="form-actions">
        <button type="button" className="quiet" onClick={() => dialog.current?.close()}>
          Giữ lại
        </button>
        <button type="button" className="quiet danger" disabled={busy} onClick={remove}>
          {busy ? "Đang xóa…" : "Xóa chuyến"}
        </button>
      </div>
    </dialog>
  );
}

export default function MyTrips() {
  const me = useMe();
  const [trips, setTrips] = useState<TripSummary[] | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const [removing, setRemoving] = useState<TripSummary | null>(null);
  const [round, setRound] = useState(0);
  const [hot, setHot] = useState<City | null>(null);
  const gap = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const places = useMemo(
    () => [...new Set(trips?.map((trip) => findCity(trip.destination)))].filter((city) => city !== null),
    [trips],
  );

  const names = useMemo(() => tripNames(trips ?? []), [trips]);
  const nameOf = (trip: TripSummary) => names.get(trip.id) ?? trip.destination;

  useEffect(() => {
    if (!me) return;
    let stale = false;
    listTrips().then((answer) => {
      if (stale) return;
      if (answer.ok) setTrips(answer.body.trips);
      else setProblem(answer.message);
    });
    // Only an extra, so a failure is not worth a message.
    listJobs().then((answer) => !stale && answer.ok && setJobs(answer.body.jobs));
    return () => {
      stale = true;
    };
  }, [me, round]);

  if (me === null) {
    return (
      <Scene title="Chuyến của tôi">
        <p>Đăng nhập để xem các chuyến bạn tạo và được mời.</p>
        <div className="form-actions">
          <SignInButton />
          <Link href="/demo" className="quiet">
            Xem chuyến mẫu
          </Link>
        </div>
      </Scene>
    );
  }
  const mine = trips?.filter((trip) => trip.role === "owner") ?? [];
  const shared = trips?.filter((trip) => trip.role !== "owner") ?? [];
  return (
    <main className="mine trips" aria-busy={!trips && !problem}>
      <div className="trips-list">
        <div className="page-head">
          <h1 ref={heading} tabIndex={-1}>
            Chuyến của tôi
          </h1>
          {trips && trips.length + jobs.length > 0 && (
            <Link href="/" className="solid">
              Lập chuyến mới
            </Link>
          )}
        </div>
        {problem && (
          <div className="page-problem" role="alert">
            <p>{problem}</p>
            <button
              type="button"
              className="quiet"
              onClick={() => {
                setProblem(null);
                setRound(round + 1);
              }}
            >
              Thử lại
            </button>
          </div>
        )}
        {!trips && !problem && (
          <div className="rows-loading">
            <p className="sr-only">Đang tải…</p>
            <span />
            <span />
            <span />
          </div>
        )}
        {jobs.length > 0 && (
          <section>
            <h2>Đang lập dở</h2>
            <ul>
              {jobs.map((job) => (
                <li key={job.id}>
                  <Link href={`/new/${job.id}`} className="is-job">
                    <Mark size={44} />
                    <strong>{job.destination || "Lịch tour"}</strong>
                    <span className="row-more">Làm tiếp</span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}
        {trips?.length === 0 && jobs.length === 0 && (
          <div className="page-empty">
            <p>Bạn chưa có chuyến nào. Nhập điểm đến là có lịch từng ngày, rồi sửa theo ý bạn.</p>
            <div className="form-actions">
              <Link href="/" className="solid">
                Lập chuyến đầu tiên
              </Link>
              <Link href="/demo" className="quiet">
                Xem chuyến mẫu
              </Link>
            </div>
          </div>
        )}
        {mine.length > 0 && (
          <section>
            {(jobs.length > 0 || shared.length > 0) && <h2>Bạn tạo</h2>}
            <ul>
              {mine.map((trip) => (
                <TripRow key={trip.id} trip={trip} name={nameOf(trip)} onHot={setHot} onDelete={() => setRemoving(trip)} />
              ))}
            </ul>
          </section>
        )}
        {shared.length > 0 && (
          <section>
            <h2>Được mời</h2>
            <ul>
              {shared.map((trip) => (
                <TripRow key={trip.id} trip={trip} name={nameOf(trip)} onHot={setHot} />
              ))}
            </ul>
          </section>
        )}
        {trips && (
          <Link href="/favourites" className="to-loved">
            Địa điểm yêu thích
          </Link>
        )}
      </div>
      {/* On a phone the list needs the room. */}
      {me && !isNarrow() && (
        <div ref={gap} className="trips-map">
          <CountryMap to={null} gap={gap} own={places} hot={hot} />
        </div>
      )}
      {removing && (
        <DeleteDialog
          trip={removing}
          name={nameOf(removing)}
          onClose={() => setRemoving(null)}
          onDeleted={() => {
            setTrips((all) => all?.filter((trip) => trip.id !== removing.id) ?? null);
            setRemoving(null);
            // The row that had the focus is gone.
            heading.current?.focus();
          }}
        />
      )}
    </main>
  );
}
