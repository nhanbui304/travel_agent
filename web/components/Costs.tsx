"use client";

import { useState } from "react";
import { abroad, exactPrice, inDong, roughly, times, tripCost, type Draft, type Extra } from "@/lib/extras";
import type { Trip } from "@/lib/trip";
import type { Extras } from "@/lib/useExtras";

type Props = {
  trip: Trip;
  extras: Extras;
  onGoToDay: (day: number) => void;
  onGoToStop: (id: string) => void;
  onOpenBooking: (id: string) => void;
};

const SHOWN = 3;

function ExpenseForm({ trip, start, onSave, onRemove, onCancel }: {
  trip: Trip;
  start?: Extra;
  onSave: (draft: Draft) => Promise<string | null>;
  onRemove?: () => Promise<string | null>;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState(start?.title ?? "");
  const [amount, setAmount] = useState(start?.amount === undefined ? "" : String(start.amount));
  const [currency, setCurrency] = useState(start?.currency ?? "VND");
  const [perPerson, setPerPerson] = useState(start?.per_person ?? false);
  const [note, setNote] = useState(start?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const run = async (work: () => Promise<string | null>) => {
    setBusy(true);
    setProblem(null);
    const failed = await work();
    setBusy(false);
    setProblem(failed);
  };
  return (
    <form
      className="form expense-form"
      onSubmit={(event) => {
        event.preventDefault();
        run(() =>
          onSave({
            kind: "expense",
            title: title.trim(),
            amount: Number(amount),
            currency,
            ...(perPerson && { per_person: true }),
            ...(note.trim() && { note: note.trim() }),
          }),
        );
      }}
    >
      <label className="wide">
        Khoản gì
        <input required autoFocus pattern=".*\S.*" maxLength={200} placeholder="Taxi, mua quà, thuê xe" value={title} onChange={(event) => setTitle(event.target.value)} />
      </label>
      <label>
        Bao nhiêu
        <input type="number" inputMode="decimal" required min={0} max={1_000_000_000} step="any" value={amount} onChange={(event) => setAmount(event.target.value)} />
      </label>
      <label>
        Cho
        <select value={perPerson ? "one" : "all"} onChange={(event) => setPerPerson(event.target.value === "one")}>
          <option value="all">Cả nhóm</option>
          <option value="one">Mỗi người</option>
        </select>
      </label>
      {trip.money.currency !== "VND" && (
        <label>
          Loại tiền
          <select value={currency} onChange={(event) => setCurrency(event.target.value)}>
            <option value="VND">VND</option>
            <option value={trip.money.currency}>{trip.money.currency}</option>
          </select>
        </label>
      )}
      <label className="wide">
        Ghi chú
        <input maxLength={2000} value={note} onChange={(event) => setNote(event.target.value)} />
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
        {onRemove && (
          <button type="button" className="quiet danger" disabled={busy} onClick={() => (asking ? run(onRemove) : setAsking(true))}>
            {asking ? "Xóa hẳn khoản này" : "Xóa"}
          </button>
        )}
      </div>
    </form>
  );
}

/** What the trip is expected to cost, and what is not in that number. */
export default function Costs({ trip, extras, onGoToDay, onGoToStop, onOpenBooking }: Props) {
  const { items, people, add, change, remove, changePeople } = extras;
  /** The id of the line being changed, or "new". */
  const [editing, setEditing] = useState<string | null>(null);
  const [allMissing, setAllMissing] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { money } = trip;
  const cost = tripCost(trip, items, people);
  const group = times(cost.total, people);
  const total = inDong(cost.total, money);
  const share = (sum: Record<string, number>) => {
    const part = inDong(sum, money);
    return total && part !== undefined ? part / total : 0;
  };
  const missing = allMissing ? cost.missing : cost.missing.slice(0, SHOWN);
  const setPeople = async (wanted: number) => setProblem(await changePeople(wanted));
  const done = (work: Promise<string | null>) =>
    work.then((failed) => {
      if (!failed) setEditing(null);
      return failed;
    });

  return (
    <div className="desk costs">
      <div className="costs-top">
        <div aria-live="polite">
          <p className="costs-main">
            <b>{cost.known ? roughly(cost.total, money) : "Chưa có giá nào"}</b> {cost.known && "mỗi người"}
          </p>
          {cost.known && (
            <p>
              {people > 1 && `${roughly(group, money)} cả nhóm`}
              {people > 1 && abroad(group, money) && ", "}
              {abroad(group, money)}
            </p>
          )}
        </div>
        <div className="people" role="group" aria-label="Số người đi">
          <button type="button" aria-label="Bớt một người" disabled={people <= 1} onClick={() => setPeople(people - 1)}>
            −
          </button>
          <span>{people} người</span>
          <button type="button" aria-label="Thêm một người" disabled={people >= 50} onClick={() => setPeople(people + 1)}>
            +
          </button>
        </div>
      </div>
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
      <ul className="cost-parts">
        {cost.parts.map((part) => (
          <li key={part.key}>
            <h2>
              {part.name}
              <b>{roughly(part.sum, money)}</b>
            </h2>
            {total !== undefined && total > 0 && (
              <span className="cost-bar" aria-hidden="true">
                <span style={{ width: `${share(part.sum) * 100}%` }} />
              </span>
            )}
            <ul>
              {part.lines.map((line) => {
                const item = items.find((other) => other.id === line.id);
                if (editing === line.id && item) {
                  return (
                    <li key={line.id}>
                      <ExpenseForm
                        trip={trip}
                        start={item}
                        onSave={(draft) => done(change({ ...draft, id: item.id }))}
                        onRemove={() => done(remove(item.id))}
                        onCancel={() => setEditing(null)}
                      />
                    </li>
                  );
                }
                const open = () => {
                  if (line.day) onGoToDay(line.day);
                  else if (item?.kind === "expense") setEditing(line.id);
                  else onOpenBooking(line.id);
                };
                return (
                  <li key={line.id}>
                    <button type="button" className="cost-line" onClick={open}>
                      <span>{line.name}</span>
                      <span>
                        {item ? exactPrice(item.amount!, item.currency) : roughly(line.sum, money)}
                        {item && people > 1 && <small>{item.per_person ? "mỗi người" : "cả nhóm"}</small>}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </li>
        ))}
      </ul>
      {editing === "new" ? (
        <ExpenseForm trip={trip} onSave={(draft) => done(add([draft]))} onCancel={() => setEditing(null)} />
      ) : (
        <button type="button" className="quiet" onClick={() => setEditing("new")}>
          Thêm khoản
        </button>
      )}
      {cost.missing.length > 0 && (
        <p className="cost-missing">
          Chưa có giá:{" "}
          {missing.map(({ id, name, stop }, index) => (
            <span key={id}>
              {index > 0 && ", "}
              <button type="button" className="link" onClick={() => (stop ? onGoToStop(id) : onOpenBooking(id))}>
                {name}
              </button>
            </span>
          ))}
          {missing.length < cost.missing.length && (
            <>
              {" và "}
              <button type="button" className="link" onClick={() => setAllMissing(true)}>
                {cost.missing.length - missing.length} chỗ khác
              </button>
            </>
          )}
        </p>
      )}
      <p className="place-muted">Giá các điểm là ước tính. Xăng xe, taxi chỉ tính khi bạn thêm vào.</p>
    </div>
  );
}
