"use client";

import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type Announcements,
  type DragEndEvent,
} from "@dnd-kit/core";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import "@/app/trip.css";
import { loadTrip, type TripResult } from "@/lib/api";
import { applyChange, type ChatMessage } from "@/lib/chat";
import { clearDraft, readDraft, saveDraft } from "@/lib/draft";
import { findPlace, isOption, isTab, nextPlace } from "@/lib/dragPlaces";
import { describeEdit, dropTarget, moveLocally, sendEdit, type Advice, type EditOp } from "@/lib/edit";
import { downloadCalendar } from "@/lib/plan";
import { saveEdit, saveUndo } from "@/lib/sharing";
import { dropSound, liftSound } from "@/lib/sound";
import { signIn, signOut } from "@/lib/supabase/session";
import { useMe } from "@/lib/supabase/useMe";
import {
  ALL_DAYS_COLOR,
  dayColor,
  parseTrip,
  placeName,
  tripSummary,
  unusedOptions,
  type DaySelection,
  type PlaceOption,
  type TripData,
} from "@/lib/trip";
import { useChat } from "@/lib/useChat";
import { reducedMotion } from "@/lib/useFlash";
import { isPhone, useSheet } from "@/lib/useSheet";
import { guideWanted } from "@/lib/guide";
import { useTripLive } from "@/lib/useTripLive";
import { useWeather } from "@/lib/weather";
import AddOption from "./AddOption";
import AddStop from "./AddStop";
import AdviceCard from "./AdviceCard";
import ArrangeDay from "./ArrangeDay";
import ChatBox from "./ChatBox";
import DayList from "./DayList";
import DayTabs from "./DayTabs";
import { Dots, Mark } from "./icons";
import KeepTrip from "./KeepTrip";
import Menu from "./Menu";
import ShareDialog from "./ShareDialog";
import SoundToggle from "./SoundToggle";
import StopPanel from "./StopPanel";
import { StopGhost } from "./StopRow";
import Suggestions from "./Suggestions";
import TripGuide from "./TripGuide";
import TripMap, { type Point } from "./TripMap";
import ViewOnlyBar from "./ViewOnlyBar";

/** `op` is missing for a change the assistant proposed. */
type LastEdit = { before: TripData; op?: EditOp; label: string; advice: Advice | null };

/** With more stops than this, a day is planned well enough. */
const FEW_STOPS = 4;

type Props = {
  original: TripData;
  /** Shows people around on their first visit. */
  welcome?: boolean;
  /** The trip was deleted, or this person may no longer open it. */
  onGone?: (result: TripResult) => void;
};

export default function TripEditor({ original, welcome, onGone }: Props) {
  // The sample trip has no access settings and lives only in this browser; others are saved on the server.
  const saved = original.access !== undefined;
  const [data, setData] = useState(() => (saved ? null : readDraft(original.id)) ?? original);
  const readOnly = data.access?.role === "view";
  // A move is shown at once, before its new times are known.
  const [preview, setPreview] = useState<TripData | null>(null);
  const [history, setHistory] = useState<TripData[]>([]);
  const [last, setLast] = useState<LastEdit | null>(null);
  const [problem, setProblem] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).has("auth_error") ? "Đăng nhập chưa thành công, thử lại nhé." : null,
  );
  const [busy, setBusy] = useState(false);
  const [stored, setStored] = useState(true);
  const [updated, setUpdated] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  // Not by itself on a trip somebody only came to look at.
  const [guiding, setGuiding] = useState(() => Boolean(welcome) && !readOnly && guideWanted());
  // The list of other places. It and the assistant share the right side, one at a time.
  const [extrasOpen, setExtrasOpen] = useState(false);
  const [asked, setAsked] = useState<{ option: PlaceOption; day: number } | null>(null);
  const chat = useChat(original.id);
  // For work that finishes later than the screen it started on.
  const latest = useRef(data);
  const working = useRef(false);
  const missed = useRef(0);

  const trip = useMemo(() => parseTrip(preview ?? data), [preview, data]);
  const options = useMemo(() => unusedOptions(trip), [trip]);
  const weather = useWeather(trip);
  const [selected, setSelected] = useState<DaySelection>(trip.days[0]?.day_number ?? "all");
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const [dragged, setDragged] = useState<string | null>(null);
  const [adding, setAdding] = useState<number | null>(null);
  const [picking, setPicking] = useState(false);
  const [point, setPoint] = useState<Point | null>(null);
  const [hotKey, setHotKey] = useState<string | null>(null);
  // Which way the list comes in when another day is chosen; none on the first look.
  const [from, setFrom] = useState<"left" | "right" | null>(null);
  const [overTab, setOverTab] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  // A stop just added, to scroll to once it is in the list.
  const goTo = useRef<string | null>(null);
  const sheet = useSheet();
  const me = useMe();
  const router = useRouter();

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: nextPlace }),
  );

  // Nothing to read here, and the last change can still be undone at the top.
  useEffect(() => {
    if (!last || last.advice) return;
    const timer = setTimeout(() => setLast(null), 7000);
    return () => clearTimeout(timer);
  }, [last]);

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
      goTo.current = added?.id ?? null;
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
    openChat(true);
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
    if (day === selected) return;
    const place = (choice: DaySelection) => (choice === "all" ? 0 : choice);
    setFrom(place(day) < place(selected) ? "left" : "right");
    setSelected(day);
    setActiveKey(null);
    setHotKey(null);
    stopAdding();
    listRef.current?.scrollTo({ top: 0 });
  };

  const openChat = (open: boolean) => {
    setChatOpen(open);
    if (open) setExtrasOpen(false);
  };
  const openExtras = (open: boolean) => {
    setExtrasOpen(open);
    if (open) setChatOpen(false);
  };

  /** Has the assistant answer in its box, so its proposal can be looked at there. */
  const askFor = (question: string, day?: number) => {
    stopAdding();
    openChat(true);
    chat.ask(question, day);
  };

  const showGuide = () => {
    setChatOpen(false);
    setExtrasOpen(false);
    setGuiding(true);
  };

  const askToAdd = (option: PlaceOption, day?: number) =>
    setAsked({ option, day: day ?? (selected === "all" ? trip.days[0]?.day_number : selected) });

  const addOption = (option: PlaceOption, day: number, automatic: boolean) => {
    if (selected !== "all") selectDay(day);
    // On a phone the list of places and the assistant cover the plan.
    if (isPhone()) {
      setExtrasOpen(false);
      setChatOpen(false);
    }
    const { name, place_id, lat, lon } = option;
    const end = trip.days.find((candidate) => candidate.day_number === day)?.activities.length ?? 0;
    edit({
      type: "add",
      day,
      ...(automatic ? {} : { index: end }),
      ...(place_id ? { place_id } : { title: name, ...(lat !== undefined && lon !== undefined && { lat, lon }) }),
    });
  };

  const activateFromMap = (key: string) => {
    setActiveKey(key);
    // Low on a phone, the sheet shows no stops at all.
    if (sheet.stop === 2) sheet.setStop(1);
    scrollToStop(key);
  };

  const scrollToStop = useCallback((key: string) => {
    // Only the list scrolls. scrollIntoView would also push the sheet up.
    const list = listRef.current;
    const stop = list?.querySelector(`[data-stop="${key}"]`);
    if (!list || !stop) return;
    const top = list.scrollTop + stop.getBoundingClientRect().top - list.getBoundingClientRect().top - 40;
    list.scrollTo?.({ top, behavior: reducedMotion() ? "auto" : "smooth" });
  }, []);

  useEffect(() => {
    if (!goTo.current) return;
    scrollToStop(goTo.current);
    goTo.current = null;
  }, [trip, activeKey, scrollToStop]);

  const move = async (op: Extract<EditOp, { type: "move" }>) => {
    // On another day it leaves this list, and the focus with it.
    if (selected !== "all" && op.day !== selected) listRef.current?.focus({ preventScroll: true });
    await edit(op);
    // The menu button is off while saving and loses the focus; it is on again after this render.
    setTimeout(() => {
      if (document.activeElement !== document.body) return;
      const button = listRef.current?.querySelector<HTMLElement>(`[data-stop="${op.id}"] .stop-tools button`);
      button?.focus({ preventScroll: true });
    });
  };

  const optionOf = (id: string | number) => options[Number(String(id).replace("option-", ""))];

  const endDrag = ({ active, over }: DragEndEvent) => {
    setDragged(null);
    setOverTab(false);
    if (isOption(active.id)) {
      const option = optionOf(active.id);
      const day = over && /^(?:end|tab)-(\d+)$/.exec(String(over.id));
      if (!option || !day) return;
      dropSound();
      return askToAdd(option, Number(day[1]));
    }
    const target = dropTarget(trip.days, String(active.id), over && String(over.id));
    if (!target) return;
    dropSound();
    move({ type: "move", id: String(active.id), ...target });
  };

  const titleOf = (id: string | number) => {
    if (isOption(id)) return optionOf(id)?.name ?? "địa điểm này";
    const stop = trip.days.flatMap((day) => day.activities).find((candidate) => candidate.id === id);
    return stop ? placeName(stop) : "điểm này";
  };
  const placeOf = (id: string | number, moving: string | number) => {
    const zone = /^(end|tab)-(\d+)$/.exec(String(id));
    return zone ? (zone[1] === "tab" || isOption(moving) ? `ngày ${zone[2]}` : `cuối ngày ${zone[2]}`) : `chỗ của ${titleOf(id)}`;
  };
  const announcements: Announcements = {
    onDragStart: ({ active }) => `Đang dời ${titleOf(active.id)}.`,
    onDragOver: ({ active, over }) => (over ? `Sẽ đặt vào ${placeOf(over.id, active.id)}.` : "Chưa ở chỗ đặt được."),
    onDragEnd: ({ active, over }) =>
      over ? `Đã thả ${titleOf(active.id)} vào ${placeOf(over.id, active.id)}.` : `Đã bỏ dời ${titleOf(active.id)}.`,
    onDragCancel: ({ active }) => `Đã bỏ dời ${titleOf(active.id)}.`,
  };

  const draggedDay = trip.days.find((day) => day.activities.some((stop) => stop.id === dragged));
  const draggedIndex = draggedDay?.activities.findIndex((stop) => stop.id === dragged) ?? -1;
  const draggedOption = dragged && isOption(dragged) ? optionOf(dragged) : undefined;
  const edited = !saved && data !== original;

  const accent =
    selected === "all" ? ALL_DAYS_COLOR : dayColor(trip.days.findIndex((day) => day.day_number === selected));
  const undoButton = history.length > 0 && (
    <button type="button" className="link" disabled={busy} onClick={undo}>
      Hoàn tác
    </button>
  );

  return (
    <main
      className="trip"
      {...sheet.root}
      style={{ ...sheet.root.style, "--day": accent } as React.CSSProperties}
    >
      <DndContext
        id="trip"
        sensors={sensors}
        collisionDetection={(args) => findPlace(args, trip.days)}
        accessibility={{
          announcements,
          screenReaderInstructions: {
            draggable: "Nhấn phím cách để nhấc điểm lên, phím mũi tên để dời, phím cách để thả, Escape để hủy.",
          },
        }}
        onDragStart={({ active }) => {
          setDragged(String(active.id));
          setHotKey(null);
          liftSound();
        }}
        onDragOver={({ over }) => setOverTab(over !== null && isTab(over.id))}
        onDragCancel={() => {
          setDragged(null);
          setOverTab(false);
        }}
        onDragEnd={endDrag}
      >
        <section className="trip-side" aria-label="Lịch trình">
          <button type="button" className="sheet-handle" aria-label="Đổi chiều cao lịch" {...sheet.handle} />
          <header className="trip-head">
            <div className="trip-bar">
              <Link href="/" className="brand" aria-label="Đi đây đi đó, về trang chủ">
                <Mark />
                <span>Đi đây đi đó</span>
              </Link>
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
              {!saved && me !== undefined && <KeepTrip data={data} me={me} onProblem={setProblem} />}
              <Menu
                className="quiet square"
                label="Trang khác và tài khoản"
                items={[
                  ...(edited ? [{ label: "Làm lại từ đầu", onSelect: reset, disabled: busy }] : []),
                  { label: "Chuyến của tôi", onSelect: () => router.push("/trips") },
                  { label: "Hướng dẫn", onSelect: showGuide },
                  me
                    ? { label: "Đăng xuất", onSelect: () => signOut() }
                    : {
                        label: "Đăng nhập",
                        onSelect: async () => {
                          if (!(await signIn())) setProblem("Chưa mở được trang đăng nhập, thử lại nhé.");
                        },
                      },
                ]}
              >
                <Dots />
              </Menu>
            </div>
            <div className="trip-title">
              <h1>{trip.destination || "Chuyến đi"}</h1>
              <p>{tripSummary(trip)}</p>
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
            </div>
            {readOnly ? (
              <ViewOnlyBar id={data.id} signInToEdit={data.access?.sign_in_to_edit ?? false} />
            ) : (
              <div className="trip-status">
                <p role="status">
                  {!saved
                    ? stored
                      ? "Chuyến mẫu, lưu trên trình duyệt này."
                      : "Đóng trang là mất các bản sửa."
                    : busy
                      ? "Đang lưu…"
                      : updated
                        ? "Vừa cập nhật thay đổi của người khác."
                        : "Đã lưu"}
                </p>
                {undoButton}
              </div>
            )}
            <DayTabs days={trip.days} selected={selected} onSelect={selectDay} />
          </header>
          <div className="trip-list" ref={listRef} tabIndex={-1} aria-busy={busy}>
            {/* A new key for each day, so the list comes in again while the camera flies. */}
            <div key={selected} className={from ? `days is-from-${from}` : "days"}>
              <DayList
                trip={trip}
                selected={selected}
                activeKey={activeKey}
                hotKey={hotKey}
                busy={busy}
                pending={preview !== null}
                readOnly={readOnly}
                weather={weather}
                onToggle={(key) => setActiveKey(activeKey === key ? null : key)}
                onHot={setHotKey}
                onMove={move}
                renderPanel={(activity) => (
                  <StopPanel
                    key={activity.id}
                    activity={activity}
                    city={trip.destination}
                    currency={trip.money.currency}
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
                      onPicking={(on) => {
                        setPicking(on);
                        // On a phone the map is behind the sheet.
                        sheet.setStop(on ? 2 : 1);
                      }}
                      onAdd={edit}
                      onCancel={stopAdding}
                      onAsk={saved ? (name) => askFor(`Tìm ${name}`) : undefined}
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
                      {saved && day.activities.length <= FEW_STOPS && (
                        <button
                          type="button"
                          className="quiet"
                          disabled={busy || chat.asking !== null}
                          onClick={() => askFor(`Gợi ý cho ngày ${day.day_number}`, day.day_number)}
                        >
                          Gợi ý cho ngày này
                        </button>
                      )}
                      {day.activities.length > 2 && (
                        <ArrangeDay data={data} day={day.day_number} busy={busy} onEdit={edit} />
                      )}
                    </div>
                  )
                }
              />
            </div>
          </div>
        </section>
        <DragOverlay dropAnimation={null} zIndex={20}>
          {draggedDay && draggedIndex >= 0 && (
            <div style={{ "--day": dayColor(trip.days.indexOf(draggedDay)) } as React.CSSProperties}>
              <StopGhost activity={draggedDay.activities[draggedIndex]} order={draggedIndex + 1} low={overTab} />
            </div>
          )}
          {draggedOption && <div className={`ghost${overTab ? " is-low" : ""}`}>{draggedOption.name}</div>}
        </DragOverlay>
        <Suggestions
          options={options}
          open={extrasOpen}
          busy={busy}
          readOnly={readOnly}
          onOpen={openExtras}
          onAdd={askToAdd}
        />
      </DndContext>
      {/* After the list, so that the keyboard reaches the plan before all the pins. */}
      <TripMap
        trip={trip}
        selected={selected}
        activeKey={activeKey}
        hotKey={hotKey}
        onActivate={activateFromMap}
        onHot={setHotKey}
        covered={sheet.covered}
        picking={picking}
        picked={point}
        onPick={(next) => {
          setPoint(next);
          setPicking(false);
          sheet.setStop(1);
        }}
      />
      {(busy || problem || last) && (
        <div className="feedback">
          {busy ? (
            <p role="status">Đang tính lại giờ…</p>
          ) : problem ? (
            <div className="advice is-problem" role="alert">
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
      <SoundToggle />
      <ChatBox
        tripId={data.id}
        trip={trip}
        onAdd={askToAdd}
        open={chatOpen}
        onOpen={openChat}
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
      {asked && (
        <AddOption
          option={asked.option}
          trip={trip}
          day={asked.day}
          onAdd={(day, automatic) => addOption(asked.option, day, automatic)}
          onClose={() => setAsked(null)}
        />
      )}
      {guiding && (
        <TripGuide
          sample={!saved}
          readOnly={readOnly}
          onShow={(whole) =>
            selectDay(whole ? "all" : ((trip.days.find((day) => day.activities.length) ?? trip.days[0])?.day_number ?? "all"))
          }
          onSheet={sheet.setStop}
          onClose={() => setGuiding(false)}
        />
      )}
      {sharing && <ShareDialog id={data.id} onClose={() => setSharing(false)} />}
    </main>
  );
}
