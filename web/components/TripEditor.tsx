"use client";

import {
  closestCenter,
  DndContext,
  DragOverlay,
  KeyboardSensor,
  PointerSensor,
  pointerWithin,
  useSensor,
  useSensors,
  type Announcements,
  type CollisionDetection,
  type DragEndEvent,
} from "@dnd-kit/core";
import { sortableKeyboardCoordinates } from "@dnd-kit/sortable";
import { useCallback, useMemo, useRef, useState } from "react";
import { clearDraft, readDraft, saveDraft } from "@/lib/draft";
import { describeEdit, dropTarget, moveLocally, sendEdit, type Advice, type EditOp } from "@/lib/edit";
import { parseTrip, type DaySelection, type TripData } from "@/lib/trip";
import AddStop from "./AddStop";
import AdviceCard from "./AdviceCard";
import DayList from "./DayList";
import DayTabs from "./DayTabs";
import StopPanel from "./StopPanel";
import { StopFace } from "./StopRow";
import TripMap, { type Point } from "./TripMap";

type LastEdit = { before: TripData; op: EditOp; label: string; advice: Advice | null };

const isTab = (id: string | number) => String(id).startsWith("tab-");

// A day tab counts only when the pointer is on it; otherwise the nearest stop does.
const collision: CollisionDetection = (args) => {
  const tabs = pointerWithin(args).filter(({ id }) => isTab(id));
  if (tabs.length) return tabs;
  return closestCenter({
    ...args,
    droppableContainers: args.droppableContainers.filter(({ id }) => !isTab(id)),
  });
};

export default function TripEditor({ original }: { original: TripData }) {
  const [data, setData] = useState(() => readDraft(original.id) ?? original);
  // A move is shown at once, before its new times are known.
  const [preview, setPreview] = useState<TripData | null>(null);
  const [history, setHistory] = useState<TripData[]>([]);
  const [last, setLast] = useState<LastEdit | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [stored, setStored] = useState(true);

  const trip = useMemo(() => parseTrip(preview ?? data), [preview, data]);
  const [selected, setSelected] = useState<DaySelection>(trip.days[0]?.day_number ?? "all");
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const [dragged, setDragged] = useState<string | null>(null);
  const [adding, setAdding] = useState<number | null>(null);
  const [picking, setPicking] = useState(false);
  const [point, setPoint] = useState<Point | null>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  const show = (next: TripData) => {
    setData(next);
    if (next === original) clearDraft(original.id);
    else setStored(saveDraft(next));
  };

  const stopAdding = () => {
    setAdding(null);
    setPicking(false);
    setPoint(null);
  };

  /** `from` differs from the current trip only when a suggestion replaces the last edit. */
  const edit = async (op: EditOp, from: TripData = data): Promise<boolean> => {
    if (busy) return false;
    setBusy(true);
    setProblem(null);
    if (op.type === "move") setPreview(moveLocally(from, op));
    const result = await sendEdit(from, op);
    setBusy(false);
    setPreview(null);
    if (!result.ok) {
      setProblem(result.message);
      return false;
    }
    if (from === data) setHistory((steps) => [...steps, data]);
    show(result.data);
    setLast({ before: from, op, label: describeEdit(from, result.data, op), advice: result.advice });
    if (op.type === "add") {
      stopAdding();
      const had = new Set(parseTrip(from).days.flatMap((day) => day.activities.map((stop) => stop.id)));
      const added = parseTrip(result.data)
        .days.flatMap((day) => day.activities)
        .find((stop) => !had.has(stop.id));
      setActiveKey(added?.id ?? null);
    }
    return true;
  };

  const undo = () => {
    const previous = history.at(-1);
    if (!previous || busy) return;
    setHistory(history.slice(0, -1));
    setLast(null);
    setProblem(null);
    show(previous);
  };

  const reset = () => {
    setHistory([...history, data]);
    setLast(null);
    setProblem(null);
    show(original);
  };

  const applySuggestion = () => {
    const suggestion = last?.advice?.suggestion;
    if (!last || !suggestion || (last.op.type !== "move" && last.op.type !== "add")) return;
    edit({ ...last.op, index: suggestion.index }, last.before);
  };

  const selectDay = (day: DaySelection) => {
    setSelected(day);
    setActiveKey(null);
    stopAdding();
    listRef.current?.scrollTo({ top: 0 });
  };

  const activateFromMap = useCallback((key: string) => {
    setActiveKey(key);
    listRef.current?.querySelector(`[data-stop="${key}"]`)?.scrollIntoView({ block: "nearest" });
  }, []);

  const endDrag = ({ active, over }: DragEndEvent) => {
    setDragged(null);
    const target = dropTarget(trip.days, String(active.id), over && String(over.id));
    if (target) edit({ type: "move", id: String(active.id), ...target });
  };

  const titleOf = (id: string | number) =>
    trip.days.flatMap((day) => day.activities).find((stop) => stop.id === id)?.title ?? "điểm này";
  const placeOf = (id: string | number) => {
    const zone = /^(end|tab)-(\d+)$/.exec(String(id));
    return zone ? `cuối ngày ${zone[2]}` : `chỗ của ${titleOf(id)}`;
  };
  const announcements: Announcements = {
    onDragStart: ({ active }) => `Đang dời ${titleOf(active.id)}.`,
    onDragOver: ({ over }) => (over ? `Sẽ đặt vào ${placeOf(over.id)}.` : "Chưa ở chỗ đặt được."),
    onDragEnd: ({ active, over }) =>
      over ? `Đã thả ${titleOf(active.id)} vào ${placeOf(over.id)}.` : `Đã bỏ dời ${titleOf(active.id)}.`,
    onDragCancel: ({ active }) => `Đã bỏ dời ${titleOf(active.id)}.`,
  };

  const draggedDay = trip.days.find((day) => day.activities.some((stop) => stop.id === dragged));
  const draggedIndex = draggedDay?.activities.findIndex((stop) => stop.id === dragged) ?? -1;
  const edited = data !== original;

  return (
    <main className="trip">
      <DndContext
        id="trip"
        sensors={sensors}
        collisionDetection={collision}
        accessibility={{
          announcements,
          screenReaderInstructions: {
            draggable: "Nhấn phím cách để nhấc điểm lên, phím mũi tên để dời, phím cách để thả, Escape để hủy.",
          },
        }}
        onDragStart={({ active }) => setDragged(String(active.id))}
        onDragCancel={() => setDragged(null)}
        onDragEnd={endDrag}
      >
        <div className="trip-side">
          <header className="trip-head">
            <h1>{trip.destination || "Chuyến đi"}</h1>
            {(edited || history.length > 0) && (
              <div className="draft">
                {edited && (
                  <p>
                    {stored
                      ? "Bản sửa chỉ lưu trên trình duyệt này."
                      : "Trình duyệt không cho lưu, bản sửa sẽ mất khi đóng trang."}
                  </p>
                )}
                {history.length > 0 && (
                  <button type="button" className="link" disabled={busy} onClick={undo}>
                    Hoàn tác
                  </button>
                )}
                {edited && (
                  <button type="button" className="link" disabled={busy} onClick={reset}>
                    Về bản gốc
                  </button>
                )}
              </div>
            )}
            <DayTabs days={trip.days} selected={selected} onSelect={selectDay} />
          </header>
          <div className="trip-list" ref={listRef} aria-busy={busy}>
            <DayList
              trip={trip}
              selected={selected}
              activeKey={activeKey}
              busy={busy}
              onToggle={(key) => setActiveKey(activeKey === key ? null : key)}
              renderPanel={(activity, day) => (
                <StopPanel
                  key={activity.id}
                  activity={activity}
                  day={day}
                  days={trip.days}
                  city={trip.destination}
                  busy={busy}
                  onEdit={edit}
                />
              )}
              renderEnd={(day) =>
                adding === day.day_number ? (
                  <AddStop
                    city={trip.destination}
                    day={day}
                    busy={busy}
                    picking={picking}
                    point={point}
                    onPicking={setPicking}
                    onAdd={edit}
                    onCancel={stopAdding}
                  />
                ) : (
                  <button
                    type="button"
                    className="quiet"
                    onClick={() => {
                      stopAdding();
                      setAdding(day.day_number);
                    }}
                  >
                    Thêm điểm
                  </button>
                )
              }
            />
          </div>
          {(busy || problem || last) && (
            <div className="feedback">
              {busy ? (
                <p className="advice" role="status">
                  Đang tính lại giờ…
                </p>
              ) : problem ? (
                <div className="advice is-bad" role="alert">
                  <p>{problem}</p>
                  <button type="button" className="quiet" onClick={() => setProblem(null)}>
                    Đóng
                  </button>
                </div>
              ) : (
                last && (
                  <AdviceCard
                    label={last.label}
                    advice={last.advice}
                    busy={busy}
                    onUndo={undo}
                    onApply={applySuggestion}
                    onClose={() => setLast(null)}
                  />
                )
              )}
            </div>
          )}
        </div>
        <DragOverlay dropAnimation={null}>
          {draggedDay && draggedIndex >= 0 && (
            <div className="stop is-lifted">
              <StopFace activity={draggedDay.activities[draggedIndex]} order={draggedIndex + 1} />
            </div>
          )}
        </DragOverlay>
      </DndContext>
      <TripMap
        trip={trip}
        selected={selected}
        activeKey={activeKey}
        onActivate={activateFromMap}
        picking={picking}
        picked={point}
        onPick={(next) => {
          setPoint(next);
          setPicking(false);
        }}
      />
    </main>
  );
}
