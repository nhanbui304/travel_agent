"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { deleteTrip, listJobs, listTrips, type Job, type TripSummary } from "@/lib/jobs";
import { signIn } from "@/lib/supabase/session";
import { useMe } from "@/lib/supabase/useMe";

const dateOf = (iso: string) => {
  const [year, month, day] = iso.split("-").map(Number);
  return day ? `${day}/${month}/${year}` : null;
};

function TripRow({ trip, onDelete }: { trip: TripSummary; onDelete?: () => void }) {
  const start = dateOf(trip.start_date);
  return (
    <li>
      <Link href={`/trip/${trip.id}`}>
        <strong>{trip.destination || "Chuyến đi"}</strong>
        <span>{[`${trip.num_days} ngày`, start && `đi ${start}`].filter(Boolean).join(", ")}</span>
        {trip.owner && (
          <span>
            {trip.owner} mời bạn {trip.role === "edit" ? "cùng sửa" : "xem"}
          </span>
        )}
      </Link>
      {onDelete && (
        <button
          type="button"
          className="quiet danger"
          aria-label={`Xóa chuyến ${trip.destination}${start ? ` đi ${start}` : ""}`}
          onClick={onDelete}
        >
          Xóa
        </button>
      )}
    </li>
  );
}

function DeleteDialog({ trip, onClose, onDeleted }: { trip: TripSummary; onClose: () => void; onDeleted: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => dialog.current?.showModal(), []);
  const remove = async () => {
    setBusy(true);
    setProblem(null);
    const answer = await deleteTrip(trip.id);
    // Already gone is just as good.
    if (answer.ok || answer.status === 404) return onDeleted();
    setProblem(answer.message);
    setBusy(false);
  };
  return (
    <dialog ref={dialog} className="share" aria-labelledby="delete-title" onClose={onClose}>
      <h2 id="delete-title">Xóa chuyến {trip.destination}?</h2>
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
      <main className="notice">
        <h1>Chuyến của tôi</h1>
        <p>Đăng nhập để xem các chuyến bạn tạo và được mời.</p>
        <button type="button" className="primary" onClick={() => signIn()}>
          Đăng nhập
        </button>
      </main>
    );
  }
  const mine = trips?.filter((trip) => trip.role === "owner") ?? [];
  const shared = trips?.filter((trip) => trip.role !== "owner") ?? [];
  return (
    <main className="mine" aria-busy={!trips && !problem}>
      <h1>Chuyến của tôi</h1>
      {problem && (
        <p role="alert">
          {problem}{" "}
          <button
            type="button"
            className="link"
            onClick={() => {
              setProblem(null);
              setRound(round + 1);
            }}
          >
            Thử lại
          </button>
        </p>
      )}
      {!trips && !problem && <p className="place-muted">Đang tải…</p>}
      {jobs.length > 0 && (
        <section>
          <h2>Đang lập dở</h2>
          <ul>
            {jobs.map((job) => (
              <li key={job.id}>
                <Link href={`/new/${job.id}`}>
                  <strong>{job.destination}</strong>
                  <span>Làm tiếp</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      {trips && mine.length === 0 && (
        <p>
          Bạn chưa có chuyến nào. <Link href="/">Lập chuyến đầu tiên</Link>
        </p>
      )}
      {mine.length > 0 && (
        <ul>
          {mine.map((trip) => (
            <TripRow key={trip.id} trip={trip} onDelete={() => setRemoving(trip)} />
          ))}
        </ul>
      )}
      {shared.length > 0 && (
        <section>
          <h2>Được mời</h2>
          <ul>
            {shared.map((trip) => (
              <TripRow key={trip.id} trip={trip} />
            ))}
          </ul>
        </section>
      )}
      {removing && (
        <DeleteDialog
          trip={removing}
          onClose={() => setRemoving(null)}
          onDeleted={() => {
            setTrips((all) => all?.filter((trip) => trip.id !== removing.id) ?? null);
            setRemoving(null);
          }}
        />
      )}
    </main>
  );
}
