"use client";

import { useRef, useState } from "react";
import type { Draft } from "@/lib/extras";
import { byGroup, isPacking, NO_GROUP, starterList, type PackingItem } from "@/lib/packing";
import type { Trip } from "@/lib/trip";
import type { Extras } from "@/lib/useExtras";
import type { DayWeather } from "@/lib/weather";
import { Close } from "./icons";

type Props = { trip: Trip; extras: Extras; weather: Record<number, DayWeather> };

function AddThing({ label, placeholder, onAdd }: { label: string; placeholder: string; onAdd: (title: string) => Promise<boolean> }) {
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="pack-add"
      onSubmit={async (event) => {
        event.preventDefault();
        if (busy || !title.trim()) return;
        setBusy(true);
        // Kept when it could not be saved, so it need not be typed again.
        if (await onAdd(title.trim())) setTitle("");
        setBusy(false);
      }}
    >
      <input aria-label={label} placeholder={placeholder} maxLength={200} enterKeyHint="done" value={title} onChange={(event) => setTitle(event.target.value)} />
      {title.trim() && (
        <button type="submit" className="quiet" disabled={busy}>
          Thêm
        </button>
      )}
    </form>
  );
}

export default function Packing({ trip, extras, weather }: Props) {
  const { items, add, change, remove } = extras;
  const things = items.filter(isPacking);
  const left = things.filter((thing) => !thing.done).length;
  const [problem, setProblem] = useState<string | null>(null);
  const [removed, setRemoved] = useState<Draft | null>(null);
  /** Groups made here that have nothing in them yet. */
  const [empty, setEmpty] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [onlyLeft, setOnlyLeft] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);

  const run = async (work: Promise<string | null>) => {
    const failed = await work;
    setProblem(failed);
    return failed === null;
  };
  const suggest = async () => {
    setBusy(true);
    await run(add(starterList(trip, items, weather)));
    setBusy(false);
  };
  const take = async ({ id, ...draft }: PackingItem) => {
    // The button that had the focus goes away with its row.
    heading.current?.focus();
    if (await run(remove(id))) setRemoved(draft);
  };

  const tick = (thing: PackingItem, done: boolean) => {
    // Its row goes away with the tick.
    if (onlyLeft) heading.current?.focus();
    run(change({ ...thing, done }));
  };

  const known = byGroup(things);
  const groups = [...known, ...empty.filter((name) => !known.some(([other]) => other === name)).map((name): [string, PackingItem[]] => [name, []])];
  const shown = onlyLeft ? groups.filter(([, inside]) => !inside.length || inside.some((thing) => !thing.done)) : groups;

  return (
    <div className="desk packing">
      {things.length > 0 ? (
        <div className="pack-top">
          <h2 ref={heading} tabIndex={-1}>
            {left ? `Còn ${left} món chưa bỏ vào vali` : "Đủ đồ rồi, đi thôi!"}
          </h2>
          <div className="pack-road" role="progressbar" aria-label="Đồ đã xếp" aria-valuemin={0} aria-valuemax={things.length} aria-valuenow={things.length - left}>
            <span style={{ width: `${((things.length - left) / things.length) * 100}%` }} />
          </div>
          <div className="choices" role="group" aria-label="Hiện món nào">
            <button type="button" aria-pressed={!onlyLeft} onClick={() => setOnlyLeft(false)}>
              Tất cả
            </button>
            <button type="button" aria-pressed={onlyLeft} onClick={() => setOnlyLeft(true)}>
              Chưa xếp
            </button>
          </div>
        </div>
      ) : (
        <>
          <h2 ref={heading} tabIndex={-1} className="desk-empty">
            Bắt đầu bằng một danh sách soạn sẵn cho chuyến {trip.destination}, rồi thêm bớt theo ý bạn.
          </h2>
          <div className="form-actions">
            <button type="button" className="solid" disabled={busy} onClick={suggest}>
              {busy ? "Đang soạn…" : "Lấy danh sách soạn sẵn"}
            </button>
          </div>
        </>
      )}
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
      {removed && (
        <p className="pack-undo" role="status">
          Đã bỏ {removed.title}.
          <button
            type="button"
            className="link"
            onClick={async () => {
              if (await run(add([removed]))) setRemoved(null);
            }}
          >
            Lấy lại
          </button>
        </p>
      )}
      <div className="desk-columns">
        {shown.map(([group, inside]) => (
          <section key={group}>
            <h3>
              {group}
              {inside.length > 0 && (
                <span>
                  {inside.filter((thing) => thing.done).length}/{inside.length}
                </span>
              )}
            </h3>
            <ul className="pack-list">
              {inside.filter((thing) => !onlyLeft || !thing.done).map((thing) => (
                <li key={thing.id}>
                  <label className={thing.done ? "is-done" : undefined}>
                    <input type="checkbox" checked={Boolean(thing.done)} onChange={(event) => tick(thing, event.target.checked)} />
                    <span>{thing.title}</span>
                  </label>
                  <button type="button" aria-label={`Bỏ ${thing.title}`} onClick={() => take(thing)}>
                    <Close />
                  </button>
                </li>
              ))}
            </ul>
            <AddThing
              label={`Thêm vào ${group}`}
              placeholder="Thêm món"
              onAdd={(title) => run(add([{ kind: "packing", title, ...(group !== NO_GROUP && { group }), done: false }]))}
            />
          </section>
        ))}
        {things.length === 0 && empty.length === 0 ? (
          <AddThing label="Thêm món đầu tiên" placeholder="Hoặc tự ghi món đầu tiên" onAdd={(title) => run(add([{ kind: "packing", title, done: false }]))} />
        ) : (
          <AddThing
            label="Tên nhóm mới"
            placeholder="Thêm nhóm, ví dụ Đồ cho bé"
            onAdd={async (title) => {
              setEmpty((names) => [...new Set([...names, title.slice(0, 60)])]);
              return true;
            }}
          />
        )}
      </div>
    </div>
  );
}
