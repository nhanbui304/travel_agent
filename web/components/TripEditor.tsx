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
import { loadTrip, type TripResult } from "@/lib/api";
import { describeEdit, dropTarget, moveLocally, sendEdit, type Advice, type EditOp } from "@/lib/edit";
import { applyChange, type ChatMessage } from "@/lib/chat";
import { downloadCalendar } from "@/lib/plan";
import { saveEdit, saveUndo } from "@/lib/sharing";
import { parseTrip, type DaySelection, type TripData } from "@/lib/trip";
import { useChat } from "@/lib/useChat";
import { useTripLive } from "@/lib/useTripLive";
import { useWeather } from "@/lib/weather";
import AddStop from "./AddStop";
import AdviceCard from "./AdviceCard";
import ArrangeDay from "./ArrangeDay";
import ChatBox from "./ChatBox";
import DayList from "./DayList";
import DayTabs from "./DayTabs";
import DemoBar from "./DemoBar";
import ShareDialog from "./ShareDialog";
import StopPanel from "./StopPanel";
import { StopFace } from "./StopRow";
import ViewOnlyBar from "./ViewOnlyBar";
import TripMap, { type Point } from "./TripMap";

/** `op` is missing for a change the assistant proposed. */
type LastEdit = { before: TripData; op?: EditOp; label: string; advice: Advice | null };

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

type Props = {
  original: TripData;
  /** The trip was deleted, or this person may no longer open it. */
  onGone?: (result: TripResult) => void;
};

export default function TripEditor({ original, onGone }: Props) {
  // The sample trip has no access settings and lives only in this browser; others are saved on the server.
  const saved = original.access !== undefined;
  const [data, setData] = useState(() => (saved ? null : readDraft(original.id)) ?? original);
  const readOnly = data.access?.role === "view";
  // A move is shown at once, before its new times are known.
  const [preview, setPreview] = useState<TripData | null>(null);
  const [history, setHistory] = useState<TripData[]>([]);
  const [last, setLast] = useState<LastEdit | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [stored, setStored] = useState(true);
  const [updated, setUpdated] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const chat = useChat(original.id);
  // For work that finishes later than the screen it started on.
  const latest = useRef(data);
  const working = useRef(false);
  const missed = useRef(0);

  const trip = useMemo(() => parseTrip(preview ?? data), [preview, data]);
  const weather = useWeather(trip);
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
    latest.current = next;
    setData(next);
    if (saved) return;
    if (next === original) clearDraft(original.id);
    else setStored(saveDraft(next));
  };

  /** Load what someone else saved. A null version means: look whether anything changed. */
  const refresh = async (version: number | null) => {
    if (version !== null && version <= (latest.current.version ?? 0)) return;
    if (working.current) {
      missed.current = Math.max(missed.current, version ?? Infinity);
      return;
    }
    const result = await loadTrip(original.id);
    if (result.status === "missing" || result.status === "forbidden") return onGone?.(result);
    if (result.status !== "ok") return;
    if (working.current) {
      missed.current = Infinity;
      return;
    }
    const now = latest.current;
    const newer = (result.data.version ?? 0) - (now.version ?? 0);
    if (newer < 0 || (newer === 0 && result.data.access?.role === now.access?.role)) return;
    show(result.data);
    if (newer > 0) {
      // Undo would take back the other person's change.
      setHistory([]);
      setLast(null);
      setUpdated(true);
    }
  };
  const others = useTripLive(original.id, saved, refresh);

  const start = () => {
    working.current = true;
    setBusy(true);
    setProblem(null);
    setUpdated(false);
  };
  const finish = (failed: boolean) => {
    working.current = false;
    setBusy(false);
    setPreview(null);
    if (!saved) return;
    const waiting = missed.current;
    missed.current = 0;
    if (failed || waiting === Infinity) refresh(null);
    else if (waiting) refresh(waiting);
  };

  const stopAdding = () => {
    setAdding(null);
    setPicking(false);
    setPoint(null);
  };

  /** `from` differs from the current trip only when a suggestion replaces the last edit. */
  const edit = async (op: EditOp, from: TripData = data): Promise<boolean> => {
    if (busy || readOnly) return false;
    start();
    if (op.type === "move") setPreview(moveLocally(from, op));
    const replacing = from !== data;
    const result = saved
      ? await saveEdit(data, op, replacing ? from.version : undefined)
      : await sendEdit(from, op);
    if (!result.ok) {
      setProblem(result.message);
      finish(true);
      return false;
    }
    // The server adds the edit to the newest version, which can hold someone else's change too.
    const alone = !saved || replacing || result.data.version === (data.version ?? 0) + 1;
    const before = alone ? from : { ...from, version: (result.data.version ?? 1) - 1 };
    if (!replacing) setHistory((steps) => (alone ? [...steps, before] : [before]));
    show(result.data);
    finish(false);
    setLast({ before, op, label: describeEdit(from, result.data, op), advice: result.advice });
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

  const applyProposal = async (message: ChatMessage) => {
    if (busy) return { ok: false, status: 0, message: "Đang lưu thay đổi khác, bạn bấm lại nhé." } as const;
    start();
    const answer = await applyChange(data.id, message.id);
    if (!answer.ok) {
      finish(true);
      return answer;
    }
    const { itinerary, version } = answer.body;
    const alone = version === (data.version ?? 0) + 1;
    const before = alone ? data : { ...data, version: (version ?? 1) - 1 };
    setHistory((steps) => (alone ? [...steps, before] : [before]));
    show({ ...data, itinerary, version });
    finish(false);
    setLast({ before, label: "Đã áp dụng đề xuất của trợ lý", advice: null });
    return answer;
  };

  const askAboutLast = () => {
    if (!last) return;
    const reasons = last.advice?.reasons.join("; ");
    setChatOpen(true);
    chat.ask(`${last.label}.${reasons ? ` ${reasons}.` : ""} Vậy có hợp lý không?`);
  };

  const undo = async () => {
    const previous = history.at(-1);
    if (!previous || busy || readOnly) return;
    if (saved) {
      start();
      const result = await saveUndo(data, previous.version ?? 0);
      if (!result.ok) {
        setProblem(result.message);
        finish(true);
        return;
      }
      show(result.data);
      finish(false);
    } else {
      setProblem(null);
      show(previous);
    }
    setHistory(history.slice(0, -1));
    setLast(null);
  };

  const reset = () => {
    setHistory([...history, data]);
    setLast(null);
    setProblem(null);
    show(original);
  };

  const applySuggestion = () => {
    const suggestion = last?.advice?.suggestion;
    if (!last || !suggestion || !last.op || (last.op.type !== "move" && last.op.type !== "add")) return;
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
  const edited = !saved && data !== original;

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
            <div className="trip-title">
              <h1>{trip.destination || "Chuyến đi"}</h1>
              {others.length > 0 && (
                <ul className="viewers" aria-label="Đang cùng xem">
                  {others.slice(0, 4).map((viewer) => (
                    <li key={viewer.id} title={viewer.name}>
                      <span aria-hidden="true">{[...viewer.name][0]?.toUpperCase()}</span>
                      <span className="sr-only">{viewer.name}</span>
                    </li>
                  ))}
                  {others.length > 4 && <li>+{others.length - 4}</li>}
                </ul>
              )}
              <button
                type="button"
                className="quiet"
                title="File .ics, mở được bằng Google Calendar, Apple Calendar và Outlook"
                onClick={async () => {
                  setProblem(null);
                  if (!(await downloadCalendar(data))) setProblem("Chưa tải được file lịch, thử lại nhé.");
                }}
              >
                Tải lịch
              </button>
              {data.access?.role === "owner" && (
                <button type="button" className="quiet" onClick={() => setSharing(true)}>
                  Chia sẻ
                </button>
              )}
            </div>
            {readOnly && <ViewOnlyBar id={data.id} signInToEdit={data.access?.sign_in_to_edit ?? false} />}
            {saved && !readOnly && (
              <div className="draft">
                <p role="status">
                  {busy ? "Đang lưu…" : updated ? "Vừa cập nhật thay đổi của người khác." : "Đã lưu"}
                </p>
                {history.length > 0 && (
                  <button type="button" className="link" disabled={busy} onClick={undo}>
                    Hoàn tác
                  </button>
                )}
              </div>
            )}
            {!saved && (
              <DemoBar data={data} stored={stored}>
                {history.length > 0 && (
                  <button type="button" className="link" disabled={busy} onClick={undo}>
                    Hoàn tác
                  </button>
                )}
                {edited && (
                  <button type="button" className="link" disabled={busy} onClick={reset}>
                    Làm lại từ đầu
                  </button>
                )}
              </DemoBar>
            )}
            <DayTabs days={trip.days} selected={selected} onSelect={selectDay} />
          </header>
          <div className="trip-list" ref={listRef} aria-busy={busy}>
            <DayList
              trip={trip}
              selected={selected}
              activeKey={activeKey}
              busy={busy}
              readOnly={readOnly}
              weather={weather}
              onToggle={(key) => setActiveKey(activeKey === key ? null : key)}
              renderPanel={(activity, day) => (
                <StopPanel
                  key={activity.id}
                  activity={activity}
                  day={day}
                  days={trip.days}
                  city={trip.destination}
                  busy={busy}
                  readOnly={readOnly}
                  savedOnly={!saved}
                  onEdit={edit}
                />
              )}
              renderEnd={(day) =>
                readOnly ? null : adding === day.day_number ? (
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
                  <div className="day-actions">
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
                    {day.activities.length > 2 && (
                      <ArrangeDay data={data} day={day.day_number} busy={busy} onEdit={edit} />
                    )}
                  </div>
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
                    onAsk={saved ? askAboutLast : undefined}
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
      <ChatBox
        tripId={data.id}
        open={chatOpen}
        onOpen={setChatOpen}
        chat={chat}
        busy={busy}
        onApply={applyProposal}
        closed={
          !saved ? (
            <p>Trợ lý chỉ giúp được với chuyến đã lưu. Bạn lưu chuyến mẫu này thành chuyến của mình ở phần đầu trang rồi hỏi nhé.</p>
          ) : readOnly ? (
            <p>
              Bạn đang chỉ xem chuyến này. {data.access?.sign_in_to_edit ? "Đăng nhập để sửa" : "Tạo bản sao để sửa"} ở phần
              đầu trang, rồi hỏi trợ lý nhé.
            </p>
          ) : undefined
        }
      />
      {sharing && <ShareDialog id={data.id} onClose={() => setSharing(false)} />}
    </main>
  );
}
