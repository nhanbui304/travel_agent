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
import "@/app/desk.css";
import { loadTrip, type TripResult } from "@/lib/api";
import { applyChange, type ChatMessage } from "@/lib/chat";
import { clearDraft, readDraft, saveDraft } from "@/lib/draft";
import { findPlace, isOption, isTab, nextPlace } from "@/lib/dragPlaces";
import { describeEdit, dropTarget, moveLocally, sendEdit, type Advice, type EditOp } from "@/lib/edit";
import { compactDong, dateOfDay, placeBookings, shortTotal, tripCost } from "@/lib/extras";
import { calendarWord, googleClientId } from "@/lib/googleCalendar";
import { downloadCalendar } from "@/lib/plan";
import { todayOf } from "@/lib/late";
import { saveEdit, saveUndo } from "@/lib/sharing";
import { dropSound, liftSound, toggleSound, useSound } from "@/lib/sound";
import { signIn, signOut } from "@/lib/supabase/session";
import { useMe } from "@/lib/supabase/useMe";
import {
  ALL_DAYS_COLOR,
  dayColor,
  parseTrip,
  placeName,
  tripSummary,
  type DaySelection,
  type PlaceOption,
  type TripData,
} from "@/lib/trip";
import { readLoved, useFavourites, type SavedPlace } from "@/lib/favourites";
import { besideTrip, type Nearby } from "@/lib/nearby";
import { isKind, isNear, isOf, kindOf, KINDS, spotKey, spotsOf, type Kind, type Spot } from "@/lib/spots";
import type { OpenStay, StayFound } from "@/lib/travelSearch";
import { useChat } from "@/lib/useChat";
import { useExtras } from "@/lib/useExtras";
import { reducedMotion } from "@/lib/useFlash";
import { AWAY, FULL, HALF, isPhone, usePhone, useSheet } from "@/lib/useSheet";
import { guideWanted } from "@/lib/guide";
import { canInstall, install } from "@/lib/install";
import { useTripLive } from "@/lib/useTripLive";
import { useRoomy } from "@/lib/useRoomy";
import { useWidths } from "@/lib/useWidths";
import { useWeather } from "@/lib/weather";
import AddOption from "./AddOption";
import AddStop from "./AddStop";
import AdviceCard from "./AdviceCard";
import { ArrangeDay, ArrangeTrip } from "./Arrange";
import Bookings, { type Desk } from "./Bookings";
import CalendarDialog from "./CalendarDialog";
import ChatBox from "./ChatBox";
import Costs from "./Costs";
import DayList from "./DayList";
import DayTabs from "./DayTabs";
import { Chevron, Dots, Mark } from "./icons";
import KeepTrip from "./KeepTrip";
import InstallHelp from "./InstallHelp";
import KindFilter from "./KindFilter";
import KindPicker from "./KindPicker";
import Menu from "./Menu";
import Packing from "./Packing";
import PanelEdge, { WIDTH_NAME } from "./PanelEdge";
import PartTabs, { type Part } from "./PartTabs";
import ShareDialog from "./ShareDialog";
import SoundToggle from "./SoundToggle";
import TextLook, { openLook } from "./TextLook";
import RunningLate from "./RunningLate";
import StopPanel from "./StopPanel";
import { StopGhost } from "./StopRow";
import Suggestions from "./Suggestions";
import TripGuide from "./TripGuide";
import TripMap, { type Point, type SidePin } from "./TripMap";
import ViewOnlyBar from "./ViewOnlyBar";
import WeatherPanel from "./WeatherPanel";

/** `op` is missing for a change the assistant proposed. */
type LastEdit = { before: TripData; op?: EditOp; label: string; advice: Advice | null };

/** With more stops than this, a day is planned well enough. */
const FEW_STOPS = 4;

const PRIVATE_PARTS: Record<Exclude<Part, "plan">, string> = {
  bookings: "Vé máy bay, khách sạn, bàn ăn đã đặt để chung một chỗ với lịch, tìm phòng và vé ngay tại đây.",
  costs: "App cộng giá các điểm, vé và phòng thành số tiền dự kiến cho mỗi người.",
  packing: "Danh sách đồ mang soạn theo nơi đến, thời tiết và cách đi lại, xếp món nào đánh dấu món đó.",
};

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
  // Until somebody opens or closes it, it is there where the screen has room for it.
  const [extrasWanted, setExtrasOpen] = useState<boolean | null>(null);
  const roomy = useRoomy();
  const [asked, setAsked] = useState<{ option: PlaceOption; day: number } | null>(null);
  const chat = useChat(original.id);
  const [part, setPart] = useState<Part>("plan");
  const [desk, setDesk] = useState<Desk>({ at: "list" });
  const [found, setFound] = useState<(StayFound | OpenStay)[]>([]);
  const [hotSide, setHotSide] = useState<string | null>(null);
  const favourites = useFavourites();
  const [loved, setLoved] = useState<SavedPlace[]>([]);
  /** As it was at first, so a card does not jump to another part of the list when its heart is pressed. */
  const [savedBefore, setSavedBefore] = useState<SavedPlace[] | null>(null);
  if (!savedBefore && favourites.places) setSavedBefore(favourites.places);
  /** The kinds of places to show on the map and on the right. None means all. */
  const [chosen, setChosen] = useState<Kind[]>([]);
  /** What the map knows of the kinds that the trip has none of. */
  const [near, setNear] = useState<Nearby | null>(null);
  const nearKinds = useMemo(() => chosen.filter(isNear), [chosen]);
  /** The other place whose details are open. Only it and the chosen kinds have a sign on the map. */
  const [looked, setLooked] = useState<Spot | null>(null);
  const choose = (kinds: Kind[]) => {
    setChosen(kinds);
    setLooked(null);
  };
  const [widths, setWidth] = useWidths();
  const keepsExtras = saved && !readOnly;
  const extras = useExtras(original.id, keepsExtras);
  // For work that finishes later than the screen it started on.
  const latest = useRef(data);
  const working = useRef(false);
  const missed = useRef(0);

  const trip = useMemo(() => parseTrip(preview ?? data), [preview, data]);
  const own = useMemo(() => spotsOf(trip, savedBefore ?? [], loved), [trip, savedBefore, loved]);
  const options = useMemo(() => {
    const read = nearKinds.length && near ? near.spots.filter((spot) => isOf(spot, nearKinds)) : [];
    // It stays when the map has moved on.
    if (looked?.from === "near" && !read.some((spot) => spotKey(spot) === spotKey(looked))) read.push(looked);
    return read.length ? [...own, ...besideTrip(read, trip, own)] : own;
  }, [own, trip, near, nearKinds, looked]);
  const extrasOpen = (extrasWanted ?? (roomy && options.length > 0)) && !chatOpen && !guiding;
  const stops = useMemo(() => trip.days.flatMap((day) => day.activities), [trip]);
  const kinds = useMemo(() => {
    const here = new Set([...stops, ...own].map(kindOf));
    return (Object.keys(KINDS) as Kind[]).filter((kind) => isNear(kind) || here.has(kind));
  }, [stops, own]);
  const filtered = useMemo(() => {
    // Looking for a shop, one still wants to see where the day goes.
    const only: Kind[] = chosen.filter((kind) => !isNear(kind));
    return new Set(only.length ? stops.filter((stop) => !only.includes(kindOf(stop))).map((stop) => stop.id) : []);
  }, [stops, chosen]);
  useEffect(() => {
    let stale = false;
    readLoved(trip.destination).then((places) => !stale && setLoved(places));
    return () => {
      stale = true;
    };
  }, [trip.destination]);
  const weather = useWeather(trip);
  const ready = keepsExtras && extras.status === "ready";
  const bookings = useMemo(() => (ready ? placeBookings(trip, extras.items) : undefined), [ready, trip, extras.items]);
  const cost = useMemo(() => (ready ? tripCost(trip, extras.items, extras.people) : undefined), [ready, trip, extras.items, extras.people]);
  const finding = part === "bookings" && desk.at === "stays";
  /** These parts lie over the map, except where a room is weighed by where it is. */
  const wide = keepsExtras && part !== "plan" && !finding;
  const sides = useMemo<SidePin[]>(() => {
    const at = <T extends { lat?: number; lon?: number }>(place: T, pin: (place: T) => Omit<SidePin, "lat" | "lon">) =>
      place.lat !== undefined && place.lon !== undefined ? [{ ...pin(place), lat: place.lat, lon: place.lon }] : [];
    if (finding) {
      const price = (stay: StayFound) => (stay.total === undefined ? "?" : compactDong(stay.total));
      const pin = (stay: StayFound | OpenStay) => ({ key: stay.name, name: stay.name, icon: "stay" as const, found: true, price: "kind" in stay ? undefined : price(stay) });
      return found.flatMap((stay) => at(stay, () => pin(stay)));
    }
    const rooms = ready ? extras.items.filter((item) => item.kind === "stay") : [];
    // The other places only when somebody looks for them, or the map would be full of signs.
    const spots = options.filter((spot) => isOf(spot, chosen) || (looked && spotKey(spot) === spotKey(looked)));
    // One that the assistant found is in no list.
    if (looked && !spots.some((spot) => spotKey(spot) === spotKey(looked))) spots.push(looked);
    return [
      ...rooms.flatMap((item) => at(item, () => ({ key: item.id, name: item.title, icon: "stay" as const }))),
      ...spots.flatMap((spot) => at(spot, () => ({ key: spotKey(spot), name: spot.name, icon: kindOf(spot), spot: true }))),
    ];
  }, [finding, found, ready, extras.items, options, chosen, looked]);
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
  const phone = usePhone();
  const sound = useSound();
  const [installing, setInstalling] = useState(false);
  const [toCalendar, setToCalendar] = useState(false);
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
  const others = useTripLive(original.id, saved, (version) => {
    refresh(version);
    // A change of the bookings comes without a version.
    if (version === null && keepsExtras) extras.load();
  });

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
    setPart("plan");
    if (day === selected) return;
    const place = (choice: DaySelection) => (choice === "all" ? 0 : choice);
    setFrom(place(day) < place(selected) ? "left" : "right");
    setSelected(day);
    setActiveKey(null);
    setHotKey(null);
    setLooked(null);
    stopAdding();
    toTop();
  };

  const toTop = () => {
    if (listRef.current) listRef.current.scrollTop = 0;
  };
  const showPart = (next: Part) => {
    if (next === part) return;
    setPart(next);
    stopAdding();
    toTop();
  };
  const showDesk = (next: Desk) => {
    setDesk(next);
    if (next.at !== "list") toTop();
    // Where to stay is weighed against everything there is to see.
    if (next.at === "stays") setSelected("all");
  };
  const openBooking = (id: string) => {
    setDesk({ at: "list", open: id });
    setPart("bookings");
    if (sheet.stop === AWAY) sheet.setStop(HALF);
  };
  const goToStop = (id: string) => {
    const day = trip.days.find((other) => other.activities.some((stop) => stop.id === id));
    if (!day) return;
    if (selected !== "all") selectDay(day.day_number);
    setPart("plan");
    setActiveKey(id);
    goTo.current = id;
  };

  const openChat = (open: boolean) => {
    setChatOpen(open);
    // On a large screen the list comes back when the assistant is closed.
    if (open && !roomy) setExtrasOpen(false);
  };
  const openExtras = (open: boolean) => {
    setExtrasOpen(open);
    if (open) setChatOpen(false);
    else setLooked(null);
  };

  /** Has the assistant answer in its box, so its proposal can be looked at there. */
  const askFor = (question: string, day?: number) => {
    stopAdding();
    openChat(true);
    chat.ask(question, day);
  };

  const saveCalendar = async () => {
    setProblem(null);
    if (googleClientId()) return setToCalendar(true);
    if (!(await downloadCalendar(data))) setProblem("Chưa tải được file lịch, thử lại nhé.");
  };

  const booked = extras.items.flatMap((item) => item.stop_id ?? []);
  const today = todayOf(trip, new Date());
  const lateFor = (number: number, now?: boolean) => {
    const day = trip.days.find((other) => other.day_number === number);
    return day?.activities.some((stop) => stop.start_time) ? (
      <RunningLate key={`late-${number}`} data={data} day={day} now={now} booked={booked} busy={busy} onEdit={edit} />
    ) : null;
  };

  const showGuide = () => {
    setChatOpen(false);
    if (!roomy) setExtrasOpen(false);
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
    const { name, place_id, lat, lon, address, category, source_url } = option;
    const end = trip.days.find((candidate) => candidate.day_number === day)?.activities.length ?? 0;
    edit({
      type: "add",
      day,
      ...(automatic ? {} : { index: end }),
      ...(place_id
        ? { place_id }
        : {
            title: name,
            ...(lat != null && lon != null && { lat, lon }),
            // The server notes an address with a warning that the position is rough, which only fits a place from an article.
            ...(source_url && address && { address }),
            ...(isKind(category) && { category }),
          }),
    });
  };

  const activateFromMap = (key: string) => {
    setActiveKey(key);
    if (part !== "plan") {
      // The list is only there after this render.
      setPart("plan");
      goTo.current = key;
    }
    // Low on a phone, the sheet shows no stops at all.
    if (sheet.stop === AWAY) sheet.setStop(HALF);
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
  }, [trip, activeKey, part, scrollToStop]);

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
      data-wide={wide || undefined}
      {...sheet.root}
      style={
        {
          ...sheet.root.style,
          "--day": accent,
          ...(widths.left && { [WIDTH_NAME.left]: `${widths.left}px` }),
          ...(widths.right && { [WIDTH_NAME.right]: `${widths.right}px` }),
        } as React.CSSProperties
      }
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
          <div className="sheet-top">
            <button type="button" className="sheet-handle" aria-label="Đổi chiều cao lịch" {...sheet.handle} />
            <button
              type="button"
              aria-label="Mở rộng lịch"
              disabled={sheet.stop === FULL}
              onClick={() => sheet.setStop(sheet.stop === AWAY ? HALF : FULL)}
            >
              <Chevron up />
            </button>
            <button
              type="button"
              aria-label="Thu nhỏ lịch"
              disabled={sheet.stop === AWAY}
              onClick={() => sheet.setStop(sheet.stop === FULL ? HALF : AWAY)}
            >
              <Chevron />
            </button>
          </div>
          <header className="trip-head">
            <div className="trip-bar">
              <Link href="/" className="brand" aria-label="Đi đây đi đó, về trang chủ">
                <Mark />
                <span>Đi đây đi đó</span>
              </Link>
              <button
                type="button"
                className="quiet on-wide"
                title="Đưa cả chuyến vào Google Calendar, Apple Calendar hoặc Outlook"
                onClick={saveCalendar}
              >
                {calendarWord()}
              </button>
              {data.access?.role === "owner" && (
                <button type="button" className="quiet on-wide" onClick={() => setSharing(true)}>
                  Chia sẻ
                </button>
              )}
              {!saved && me !== undefined && <KeepTrip data={data} me={me} onProblem={setProblem} />}
              <Menu
                className="quiet square"
                label="Trang khác và tài khoản"
                items={[
                  // There is no room for these buttons on a phone.
                  ...(phone
                    ? [
                        { label: calendarWord(), onSelect: saveCalendar },
                        ...(data.access?.role === "owner" ? [{ label: "Chia sẻ", onSelect: () => setSharing(true) }] : []),
                        { label: "Giao diện và cỡ chữ", onSelect: openLook },
                        { label: sound ? "Tắt tiếng" : "Bật tiếng", onSelect: toggleSound },
                        { label: "Hướng dẫn", onSelect: showGuide },
                        ...(canInstall() ? [{ label: "Cài app vào điện thoại", onSelect: async () => setInstalling(!(await install())) }] : []),
                        { label: "Trang chủ", onSelect: () => router.push("/") },
                      ]
                    : []),
                  ...(edited ? [{ label: "Làm lại từ đầu", onSelect: reset, disabled: busy }] : []),
                  { label: "Chuyến của tôi", onSelect: () => router.push("/trips") },
                  { label: "Địa điểm yêu thích", onSelect: () => router.push("/favourites") },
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
            {/* Put away, the name is all that is left, so it opens the plan too. The arrow does the same for the keyboard. */}
            <div className="trip-title" onClick={() => sheet.stop === AWAY && sheet.setStop(HALF)}>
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
                <p role="status" className={saved && !busy && !updated ? "is-calm" : undefined}>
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
            {!readOnly && <PartTabs part={part} onSelect={showPart} />}
            {(part === "plan" || readOnly) && <DayTabs days={trip.days} selected={selected} onSelect={selectDay} />}
          </header>
          <div className="trip-list" ref={listRef} tabIndex={-1} aria-busy={busy}>
            {part !== "plan" && !saved && (
              <div className="desk">
                <p className="desk-empty">{PRIVATE_PARTS[part]}</p>
                <p>Đây là chuyến mẫu. Lưu thành chuyến của bạn là dùng được phần này.</p>
                {me !== undefined && (
                  <div className="form-actions">
                    <KeepTrip data={data} me={me} onProblem={setProblem} />
                  </div>
                )}
              </div>
            )}
            {part !== "plan" && keepsExtras && extras.status === "loading" && <p className="desk-empty">Đang tải…</p>}
            {part !== "plan" && keepsExtras && extras.status === "failed" && (
              <div className="desk" role="alert">
                <p>Chưa tải được phần này. Lịch trình vẫn dùng bình thường.</p>
                <div className="form-actions">
                  <button type="button" className="quiet" onClick={extras.load}>
                    Thử lại
                  </button>
                </div>
              </div>
            )}
            {/* Stays while another part is shown, so nothing typed or found is lost. */}
            {ready && (
              <div hidden={part !== "bookings"}>
                <Bookings
                  trip={trip}
                  extras={extras}
                  desk={desk}
                  onDesk={showDesk}
                  onStays={setFound}
                  hotStay={hotSide}
                  onHotStay={setHotSide}
                  onGoToStop={goToStop}
                />
              </div>
            )}
            {ready && part === "costs" && (
              <Costs trip={trip} extras={extras} busy={busy} onEdit={edit} onGoToStop={goToStop} onOpenBooking={openBooking} />
            )}
            {ready && part === "packing" && <Packing trip={trip} extras={extras} weather={weather} />}
            {today !== undefined && part === "plan" && !readOnly && (selected === "all" || selected === today) && lateFor(today, true)}
            {/* A new key for each day, so the list comes in again while the camera flies. */}
            <div key={selected} hidden={part !== "plan"} className={from ? `days is-from-${from}` : "days"}>
              <DayList
                trip={trip}
                selected={selected}
                activeKey={activeKey}
                hotKey={hotKey}
                busy={busy}
                pending={preview !== null}
                today={today}
                readOnly={readOnly}
                weather={weather}
                bookings={bookings}
                onBooking={openBooking}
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
                    onBook={
                      ready
                        ? () => {
                            const day = trip.days.find((other) => other.activities.some((stop) => stop.id === activity.id));
                            showPart("bookings");
                            setDesk({
                              at: "form",
                              start: {
                                kind: activity.is_meal || activity.category === "food" || activity.category === "cafe" ? "meal" : "ticket",
                                title: placeName(activity),
                                stop_id: activity.id,
                                start_date: day && dateOfDay(trip, day.day_number),
                                start_time: activity.start_time,
                              },
                            });
                          }
                        : undefined
                    }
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
                        sheet.setStop(on ? AWAY : HALF);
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
                      {day.day_number !== today && lateFor(day.day_number)}
                    </div>
                  )
                }
              />
            </div>
            {part === "plan" && !readOnly && trip.days.length > 1 && (
              <div className="trip-order">
                <ArrangeTrip
                  data={data}
                  busy={busy}
                  keep={booked}
                  onEdit={edit}
                />
              </div>
            )}
            {part === "plan" && cost?.known && (
              <button type="button" className="trip-total" onClick={() => showPart("costs")}>
                Dự kiến <b>{shortTotal(cost.total, trip.money)}</b>
              </button>
            )}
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
          city={trip.destination}
          options={options}
          kinds={kinds}
          chosen={chosen}
          onChoose={choose}
          center={near?.center ?? null}
          hot={hotSide}
          onHot={setHotSide}
          looked={looked && spotKey(looked)}
          onLook={setLooked}
          onMap={() => {
            setExtrasOpen(false);
            sheet.setStop(AWAY);
          }}
          savedOnly={!saved || readOnly}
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
          sheet.setStop(HALF);
        }}
        filtered={filtered}
        sides={sides}
        hotSide={hotSide ?? (looked && spotKey(looked))}
        onHotSide={setHotSide}
        onSide={(key) => {
          const spot = options.find((other) => spotKey(other) === key);
          if (spot) {
            openExtras(true);
            setLooked(spot);
          } else if (finding) {
            setHotSide(key);
            if (sheet.stop === AWAY) sheet.setStop(HALF);
          } else if (looked && spotKey(looked) === key) openChat(true);
          else openBooking(key);
        }}
        near={nearKinds}
        onNear={setNear}
        look={looked && { key: spotKey(looked), lat: looked.lat, lon: looked.lon, beside: chatOpen && !isPhone() }}
      >
        <WeatherPanel trip={trip} weather={weather} selected={selected} onSelect={selectDay} />
      </TripMap>
      <PanelEdge side="left" of="lịch" width={widths.left} onWidth={(width) => setWidth("left", width)} />
      {extrasOpen && (
        <PanelEdge side="right" of="danh sách địa điểm" width={widths.right} onWidth={(width) => setWidth("right", width)} />
      )}
      {phone ? (
        <KindPicker kinds={kinds} chosen={chosen} onChange={choose} count={options.length} onList={() => openExtras(true)} />
      ) : (
        <KindFilter className="is-map" kinds={kinds} chosen={chosen} onChange={choose} />
      )}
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
      {toCalendar && <CalendarDialog data={data} email={me?.email} onClose={() => setToCalendar(false)} />}
      {installing && <InstallHelp onClose={() => setInstalling(false)} />}
      <div className="map-tools">
        <SoundToggle />
        <TextLook />
        <button type="button" className="ask" aria-label="Hướng dẫn" title="Hướng dẫn" onClick={showGuide}>
          ?
        </button>
      </div>
      <ChatBox
        tripId={data.id}
        trip={trip}
        onAdd={askToAdd}
        onLook={(place) => {
          setPart("plan");
          setLooked({ ...place, from: "trip" });
          // There the assistant lies over the map.
          if (!isPhone()) return;
          setChatOpen(false);
          sheet.setStop(AWAY);
        }}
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
