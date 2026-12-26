"use client";

import { useState } from "react";
import type { EditOp } from "@/lib/edit";
import { abroad, COST_KINDS, dateOfDay, dayOfDate, exactPrice, inDong, roughly, rowPrice, times, tripCost, type CostRow, type CostTable, type Draft, type Extra } from "@/lib/extras";
import { ALL_DAYS_COLOR, dayColor, formatDayDate, type Activity, type Trip } from "@/lib/trip";
import type { Extras } from "@/lib/useExtras";

type Props = {
  trip: Trip;
  extras: Extras;
  busy: boolean;
  onEdit: (op: EditOp) => Promise<boolean>;
  onGoToStop: (id: string) => void;
  onOpenBooking: (id: string) => void;
};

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
  const [date, setDate] = useState((dayOfDate(trip, start?.start_date) && start?.start_date) || "");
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
            ...(date && { start_date: date }),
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
      {trip.startDate && (
        <label>
          Ngày
          <select value={date} onChange={(event) => setDate(event.target.value)}>
            <option value="">Cả chuyến</option>
            {trip.days.map(({ day_number: day }) => (
              <option key={day} value={dateOfDay(trip, day)}>
                Ngày {day}
              </option>
            ))}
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

/** The price of a stop, which starts as the app's guess. */
function PriceForm({ stop, row, trip, people, busy, onSave, onCancel }: {
  stop: Activity;
  row: CostRow;
  trip: Trip;
  people: number;
  busy: boolean;
  onSave: (price: number | null) => Promise<boolean>;
  onCancel: () => void;
}) {
  const { currency } = trip.money;
  const guess = row.sum && Math.round(row.sum[currency]);
  const [price, setPrice] = useState(guess === undefined ? "" : String(guess));
  const [failed, setFailed] = useState(false);
  const { price_min: min, price_max: max, price_own: own } = stop;
  const range = !own && min !== undefined && max !== undefined && min !== max;
  const typed = price.trim() === "" ? null : Number(price);
  return (
    <form
      className="form price-form"
      onSubmit={async (event) => {
        event.preventDefault();
        setFailed(!(await onSave(typed)));
      }}
      onKeyDown={(event) => event.key === "Escape" && onCancel()}
    >
      <p className="wide">
        <b>{row.name}</b>
      </p>
      <label>
        Mỗi người ({currency === "VND" ? "đ" : currency})
        <input
          type="number"
          inputMode="numeric"
          autoFocus
          min={0}
          max={10_000_000}
          step={1}
          value={price}
          onFocus={(event) => event.target.select()}
          onChange={(event) => setPrice(event.target.value)}
        />
      </label>
      <p className="place-muted wide" aria-live="polite">
        {range && `App gợi ý ${exactPrice(min, currency)}–${exactPrice(max, currency)}. `}
        {typed !== null && typed > 0 && people > 1 && `Cả nhóm ${people} người: ${exactPrice(typed * people, currency)}. `}
        Miễn phí thì ghi 0, chưa biết thì để trống.
      </p>
      {failed && (
        <p className="problem wide" role="alert">
          Chưa lưu được giá, thử lại nhé.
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

/** What the trip is expected to cost: a table for each day, and beside them what it all comes to. */
export default function Costs({ trip, extras, busy, onEdit, onGoToStop, onOpenBooking }: Props) {
  const { items, people, add, change, remove, changePeople } = extras;
  /** The id of the line being changed, or "new". */
  const [editing, setEditing] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const { money } = trip;
  const cost = tripCost(trip, items, people);
  const group = times(cost.total, people);
  const most = Math.max(...cost.kinds.map(({ sum }) => inDong(sum, money) ?? 0));
  // Without a rate they cannot be drawn on one scale.
  const drawn = inDong(cost.total, money) !== undefined && most > 0;
  const setPeople = async (wanted: number) => setProblem(await changePeople(wanted));
  const done = (work: Promise<string | null>) =>
    work.then((failed) => {
      if (!failed) setEditing(null);
      return failed;
    });
  const open = ({ item, stop, sum }: CostRow) => {
    if (item?.kind === "expense") setEditing(item.id);
    else if (item && (!stop || (sum && item.amount !== undefined))) onOpenBooking(item.id);
    else onGoToStop(stop!);
  };

  const stops = new Map(trip.days.flatMap((day) => day.activities.map((stop) => [stop.id, stop] as const)));
  /** The stop whose own price a row shows; a booking or an added cost has its price in its own form. */
  const pricedStop = ({ item, stop }: CostRow) => (stop && item?.amount === undefined ? stops.get(stop) : undefined);
  const openPrice = (row: CostRow) => (pricedStop(row) ? setEditing(row.id) : open(row));
  const savePrice = async (stop: Activity, price: number | null) => {
    const saved = await onEdit({ type: "update", id: stop.id, price_min: price, price_max: price });
    if (saved) setEditing(null);
    return saved;
  };

  const tableOf = ({ day, rows, sum, missing }: CostTable) => {
    const name = day ? `Ngày ${day}` : "Chung cả chuyến";
    const date = day && formatDayDate(trip.startDate, day);
    const color = day ? dayColor(trip.days.findIndex((other) => other.day_number === day)) : ALL_DAYS_COLOR;
    return (
      <table key={day ?? 0} className="cost-table" style={{ "--day": color } as React.CSSProperties}>
        <caption>
          {name}
          {date && <span>{date}</span>}
        </caption>
        <thead>
          <tr>
            <th scope="col">Hoạt động</th>
            <th scope="col" className="cost-kind">
              Loại
            </th>
            <th scope="col" className="cost-sum">
              Mỗi người
            </th>
            {people > 1 && (
              <th scope="col" className="cost-sum is-group">
                Cả nhóm
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const stop = pricedStop(row);
            if (stop && editing === row.id) {
              return (
                <tr key={row.id}>
                  <td colSpan={people > 1 ? 4 : 3}>
                    <PriceForm
                      stop={stop}
                      row={row}
                      trip={trip}
                      people={people}
                      busy={busy}
                      onSave={(price) => savePrice(stop, price)}
                      onCancel={() => setEditing(null)}
                    />
                  </td>
                </tr>
              );
            }
            return editing === row.id && row.item ? (
              <tr key={row.id}>
                <td colSpan={people > 1 ? 4 : 3}>
                  <ExpenseForm
                    trip={trip}
                    start={row.item}
                    onSave={(draft) => done(change({ ...draft, id: row.id }))}
                    onRemove={() => done(remove(row.id))}
                    onCancel={() => setEditing(null)}
                  />
                </td>
              </tr>
            ) : (
              <tr key={row.id}>
                <th scope="row">
                  <div className="cost-what">
                    <button type="button" className="cost-name" onClick={() => open(row)}>
                      {row.time && <time>{row.time}</time>} <span>{row.name}</span>
                    </button>
                    {row.item && row.item.kind !== "expense" && (
                      <span className={`cost-booked${row.item.pending ? " is-pending" : ""}`}>{row.item.pending ? "Định đặt" : "Đã đặt"}</span>
                    )}
                  </div>
                </th>
                <td className="cost-kind">{COST_KINDS[row.kind]}</td>
                <td className={`cost-sum${row.sum ? "" : " is-unknown"}`}>
                  <button type="button" className="cost-price" aria-label={`Sửa giá ${row.name}, ${rowPrice(row, 1, money)}`} onClick={() => openPrice(row)}>
                    {rowPrice(row, 1, money)}
                  </button>
                </td>
                {people > 1 && <td className="cost-sum is-group">{row.sum && Object.values(row.sum).some(Boolean) ? rowPrice(row, people, money) : ""}</td>}
              </tr>
            );
          })}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row">
              {day ? `Tổng ngày ${day}` : "Tổng phần chung"}
              {missing > 0 && <small>chưa gồm {missing} mục chưa rõ giá</small>}
            </th>
            <td className="cost-kind" />
            <td className="cost-sum">{missing < rows.length && roughly(sum, money, 1000)}</td>
            {people > 1 && <td className="cost-sum is-group">{missing < rows.length && roughly(times(sum, people), money, 1000)}</td>}
          </tr>
        </tfoot>
      </table>
    );
  };

  return (
    <div className="desk costs">
      <div className="costs-page">
        <section className="costs-side" aria-label="Tổng cả chuyến">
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
          {problem && (
            <p className="problem" role="alert">
              {problem}
            </p>
          )}
          {cost.kinds.length > 0 && (
            <div className="cost-kinds">
              <h2>Mỗi người, theo loại</h2>
              <ul>
                {cost.kinds.map(({ key, name, sum }) => (
                  <li key={key}>
                    <span>{name}</span>
                    <b>{Object.values(sum).some(Boolean) ? roughly(sum, money) : "Miễn phí"}</b>
                    {drawn && (
                      <span className="cost-bar" aria-hidden="true">
                        <span style={{ width: `${((inDong(sum, money) ?? 0) / most) * 100}%` }} />
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {cost.missing > 0 && <p className="cost-missing">{cost.missing} mục chưa rõ giá nên chưa tính vào tổng.</p>}
          <p className="place-muted">Giá có dấu ~ là app gợi ý. Bấm vào giá để sửa theo thực tế. Xăng xe, taxi chỉ tính khi bạn thêm vào.</p>
        </section>
        <div className="cost-days">
          {cost.tables.map(tableOf)}
          {editing === "new" ? (
            <ExpenseForm trip={trip} onSave={(draft) => done(add([draft]))} onCancel={() => setEditing(null)} />
          ) : (
            <button type="button" className="quiet" onClick={() => setEditing("new")}>
              Thêm khoản
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
