"use client";

import "@/app/home.css";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useEffectEvent, useRef, useState, type ReactNode } from "react";
import { findCity, type City } from "@/lib/cities";
import { GUIDE_LINK } from "@/lib/guide";
import { canInstall, install } from "@/lib/install";
import { readQuota, startEmpty, startPlan, type CityChoice, type Quota } from "@/lib/jobs";
import { makesTripsFree, readKeys } from "@/lib/ownKeys";
import { signIn } from "@/lib/supabase/session";
import { useMe } from "@/lib/supabase/useMe";
import { pictureProblem, takeTour } from "@/lib/tourPicture";
import {
  cleanDraft,
  EMPTY_DRAFT,
  forgetForm,
  keepDraft,
  mergeDraft,
  readDraft,
  sendDraft,
  toPlanForm,
  type DraftOrigin,
  type TripDraft,
} from "@/lib/tripDraft";
import { usePhone } from "@/lib/useSheet";
import CountryMap from "./CountryMap";
import HomeChat, { type ChatEntry } from "./HomeChat";
import InstallHelp from "./InstallHelp";
import PlanForm from "./PlanForm";
import TourForm from "./TourForm";

type Panel = "none" | "form" | "tour";

type Props = {
  today: string;
  /** The example of a picture and its trip, which the server has already drawn. */
  tourExample?: ReactNode;
};

/** Finds a map city even when the server formatted it as "Kyoto, Nhật Bản". */
function mapCity(destination: string, country: string | null): City | null {
  const exact = findCity(destination);
  if (exact) return exact;
  const before = destination.split(",")[0];
  const maybe = before !== destination ? findCity(before) : null;
  return maybe && (!country || (maybe.country ?? "VN") === country) ? maybe : null;
}

export default function Home({ today, tourExample }: Props) {
  const router = useRouter();
  const me = useMe();
  const phone = usePhone();
  const [installing, setInstalling] = useState(false);
  const gap = useRef<HTMLDivElement>(null);
  const start = useRef<HTMLDivElement>(null);

  // One shared draft across chat, summary card and manual form.
  const [draft, setDraft] = useState<TripDraft>(EMPTY_DRAFT);
  const [panel, setPanel] = useState<Panel>("none");
  const forgotten = useRef(false);

  // Chat state.
  const [entries, setEntries] = useState<ChatEntry[]>([]);
  const [pending, setPending] = useState<string | null>(null);
  const [cardAt, setCardAt] = useState<number | null>(null);
  const [chatText, setChatText] = useState("");
  const [chatProblem, setChatProblem] = useState<string | null>(null);
  const nextId = useRef(1);

  // One trip-launching state shared by both summary card and manual form.
  const [busy, setBusy] = useState(false);
  const [planProblem, setPlanProblem] = useState<string | null>(null);
  const [serverCities, setServerCities] = useState<CityChoice | null>(null);
  const [lastLaunch, setLastLaunch] = useState<{ mode: "plan" | "empty"; origin: DraftOrigin }>({
    mode: "plan",
    origin: "form",
  });
  const [ownKeys, setOwnKeys] = useState(false);
  const [quota, setQuota] = useState<Quota | null>(null);

  // Tour-from-picture state.
  const [image, setImage] = useState<File | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [tourProblem, setTourProblem] = useState<string | null>(null);

  const chooseImage = (file: File | null) => {
    const wrong = file && pictureProblem(file);
    setTourProblem(wrong);
    if (!wrong) setImage(file);
  };

  const openForm = () => {
    setPanel("form");
    setDraft((current) => ({
      ...current,
      num_days: current.num_days ?? 3,
      start_date: current.start_date ?? today,
    }));
  };
  const showForm = useEffectEvent(openForm);

  // Restore either a tour picture or a trip draft kept across sign-in.
  useEffect(() => {
    const keptTour = takeTour();
    if (keptTour) {
      /* eslint-disable react-hooks/set-state-in-effect -- the server does not know what this browser keeps */
      setPanel("tour");
      setImage(keptTour.image);
      setFields(keptTour.fields);
      return;
    }
    const kept = readDraft(today);
    if (!kept) return;
    setDraft(kept.draft);
    if (kept.from === "form") {
      setPanel("form");
      return;
    }
    let cancelled = false;
    const sent = cleanDraft(kept.draft);
    setPending("");
    /* eslint-enable react-hooks/set-state-in-effect */
    // Empty text only fetches the next question or confirms completeness, with no AI turn spent.
    sendDraft("", sent).then((answer) => {
      if (cancelled) return;
      setPending(null);
      if (answer.ok) {
        const id = nextId.current++;
        setDraft((current) => mergeDraft(current, sent, answer.body.draft));
        setEntries([{ id, who: "theirs", text: answer.body.reply, cities: answer.body.cities }]);
        setCardAt(answer.body.complete ? id : null);
      } else {
        // Never leave the page blank when restoring fails: show why and open the form with what is known.
        setChatProblem(answer.message);
        showForm();
      }
    });
    return () => {
      cancelled = true;
    };
  }, [today]);

  // Keep the draft across sign-in even if the visitor uses the header sign-in button.
  // Skip while a request/restore is in flight so a pending chat restore is not overwritten as "form".
  useEffect(() => {
    if (forgotten.current || pending !== null) return;
    if (entries.length > 0) keepDraft(draft, "chat");
    else if (draft.destination) keepDraft(draft, "form");
  }, [draft, entries.length, pending]);

  useEffect(() => {
    if (!me) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the server does not know what this browser keeps
    setOwnKeys(makesTripsFree(readKeys()));
    readQuota().then((answer) => answer.ok && setQuota(answer.body));
  }, [me]);

  // A picture may be dropped or pasted anywhere on the page.
  const take = useEffectEvent((event: Event, files: FileList | undefined) => {
    if (!files?.length) return;
    event.preventDefault();
    setPanel("tour");
    chooseImage(files[0]);
    start.current?.scrollIntoView?.({ block: "nearest" });
  });
  useEffect(() => {
    const paste = (event: ClipboardEvent) => take(event, event.clipboardData?.files);
    const drop = (event: DragEvent) => take(event, event.dataTransfer?.files);
    // Without this the browser would open the picture instead.
    const over = (event: DragEvent) => event.dataTransfer?.types.includes("Files") && event.preventDefault();
    window.addEventListener("paste", paste);
    window.addEventListener("drop", drop);
    window.addEventListener("dragover", over);
    return () => {
      window.removeEventListener("paste", paste);
      window.removeEventListener("drop", drop);
      window.removeEventListener("dragover", over);
    };
  }, []);

  const patchDraft = (patch: Partial<TripDraft>) => {
    if ("destination" in patch) setServerCities(null);
    setPlanProblem(null);
    setDraft((current) => ({ ...current, ...patch }));
  };

  const editFormDestination = (text: string) => {
    setServerCities(null);
    setPlanProblem(null);
    const city = findCity(text);
    setDraft((current) => ({
      ...current,
      destination: text,
      country: city ? (city.country ?? "VN") : null,
    }));
  };

  const sendMessage = async (message: string) => {
    if (pending !== null) return;
    const sent = cleanDraft(draft);
    setChatText("");
    setChatProblem(null);
    setPlanProblem(null);
    setServerCities(null);
    setPending(message);
    const answer = await sendDraft(message, sent);
    setPending(null);
    if (!answer.ok) {
      // Put the unsent text back so the visitor can edit or retry.
      setChatText((current) => current || message);
      setChatProblem(answer.message);
      if (answer.status === 429 || answer.status === 503) openForm();
      return;
    }
    setDraft((current) => mergeDraft(current, sent, answer.body.draft));
    const userId = nextId.current++;
    const replyId = nextId.current++;
    setEntries((current) => [
      ...current,
      { id: userId, who: "mine", text: message },
      { id: replyId, who: "theirs", text: answer.body.reply, cities: answer.body.cities },
    ]);
    setCardAt(answer.body.complete ? replyId : null);
  };

  const chooseChatCity = async (city: string, country: string) => {
    if (pending !== null) return;
    const known = findCity(city);
    // Keep the country for cities not in the local list so the server knows which one is meant.
    const destination = known ? city : `${city}, ${country}`;
    const countryCode = known ? (known.country ?? "VN") : null;
    const sent = cleanDraft({ ...draft, destination, country: countryCode });
    setDraft((current) => ({ ...current, destination, country: countryCode }));
    setChatProblem(null);
    setPlanProblem(null);
    setServerCities(null);
    setPending(city);
    const answer = await sendDraft("", sent);
    setPending(null);
    if (!answer.ok) {
      setChatProblem(answer.message);
      if (answer.status === 429 || answer.status === 503) openForm();
      return;
    }
    setDraft((current) => mergeDraft(current, sent, answer.body.draft));
    const userId = nextId.current++;
    const replyId = nextId.current++;
    setEntries((current) => [
      ...current,
      { id: userId, who: "mine", text: city },
      { id: replyId, who: "theirs", text: answer.body.reply, cities: answer.body.cities },
    ]);
    setCardAt(answer.body.complete ? replyId : null);
  };

  const launch = async (mode: "plan" | "empty", origin: DraftOrigin, nextDraft: TripDraft = draft) => {
    setLastLaunch({ mode, origin });
    const destination = nextDraft.destination.trim();
    if (!destination) {
      setPlanProblem("Bạn muốn đi đâu? Nhập điểm đến nhé.");
      return;
    }
    if (!nextDraft.num_days) {
      setPlanProblem("Bạn đi mấy ngày? Chọn số ngày nhé.");
      return;
    }
    if (!nextDraft.start_date) {
      setPlanProblem("Bạn đi hôm nào? Chọn ngày đi nhé.");
      return;
    }
    if (nextDraft.start_date < today) {
      setPlanProblem("Ngày đi đã qua rồi. Bạn chọn ngày khác nhé.");
      return;
    }
    setBusy(true);
    setPlanProblem(null);
    setServerCities(null);
    keepDraft(nextDraft, origin);
    if (!me) {
      if (!(await signIn())) setPlanProblem("Chưa mở được trang đăng nhập, thử lại nhé.");
    } else {
      const answer = await (mode === "empty" ? startEmpty : startPlan)(toPlanForm(nextDraft));
      if (!answer.ok) setPlanProblem(answer.message);
      else if ("id" in answer.body) {
        if (mode === "plan") return router.push(`/new/${answer.body.id}`);
        forgotten.current = true;
        forgetForm();
        return router.push(`/trip/${answer.body.id}`);
      } else {
        setServerCities(answer.body);
      }
    }
    setBusy(false);
  };

  const chooseServerCity = (city: string, country: string) => {
    const known = findCity(city);
    const destination = known ? city : `${city}, ${country}`;
    const nextDraft: TripDraft = {
      ...draft,
      destination,
      country: known ? (known.country ?? "VN") : null,
    };
    setDraft(nextDraft);
    launch(lastLaunch.mode, lastLaunch.origin, nextDraft);
  };

  const sendPicture = () => {
    setPanel("tour");
    window.scrollTo?.({ top: 0 });
    // The form is only there to be focused after this render.
    setTimeout(() => start.current?.querySelector<HTMLElement>(".drop button")?.focus({ preventScroll: true }));
  };

  const talking = entries.length > 0 || pending !== null;

  return (
    <main className="home">
      <section className={`hero${talking ? " talking" : ""}`} aria-labelledby="plan-title">
        <div className="hero-text">
          <h1 id="plan-title">Bạn muốn đi đâu?</h1>
          <p className="lead">
            Viết một câu như đang nhắn cho bạn bè. App hỏi thêm chỗ còn thiếu rồi dựng lịch có giờ, quãng đường và bản đồ.
          </p>
          <Link href={GUIDE_LINK} className="hero-guide">
            Lần đầu ghé? Đi thử một vòng
          </Link>
          {phone && canInstall() && (
            <button type="button" className="hero-install" onClick={async () => setInstalling(!(await install()))}>
              Cài app vào điện thoại
            </button>
          )}
          {installing && <InstallHelp onClose={() => setInstalling(false)} />}
        </div>
        <div ref={gap} className="hero-gap" />
        <div ref={start} className="start">
          <HomeChat
            draft={draft}
            today={today}
            me={me}
            entries={entries}
            pending={pending}
            cardAt={cardAt}
            chatProblem={chatProblem}
            text={chatText}
            onText={setChatText}
            onSend={sendMessage}
            onChooseChatCity={chooseChatCity}
            onPatch={patchDraft}
            busy={busy}
            planProblem={lastLaunch.origin === "chat" ? planProblem : null}
            serverCities={lastLaunch.origin === "chat" ? serverCities : null}
            ownKeys={ownKeys}
            quota={quota}
            onLaunch={(mode) => launch(mode, "chat")}
            onChooseServerCity={chooseServerCity}
          />
          <div className="others">
            <button
              type="button"
              className="link"
              aria-expanded={panel === "form"}
              aria-controls="plan-fields"
              onClick={() => (panel === "form" ? setPanel("none") : openForm())}
            >
              {panel === "form" ? "Ẩn các ô" : "Tự điền từng ô"}
            </button>
            <button
              type="button"
              className="link"
              aria-expanded={panel === "tour"}
              aria-controls="tour-fields"
              onClick={() => setPanel((current) => (current === "tour" ? "none" : "tour"))}
            >
              Gửi ảnh lịch trình
            </button>
          </div>
          <div id="plan-fields" className="folded" hidden={panel !== "form"}>
            {panel === "form" && (
              <PlanForm
                me={me}
                today={today}
                draft={draft}
                busy={busy}
                problem={lastLaunch.origin === "form" ? planProblem : null}
                cities={lastLaunch.origin === "form" ? serverCities : null}
                ownKeys={ownKeys}
                quota={quota}
                onDestination={editFormDestination}
                onPatch={patchDraft}
                onSubmit={(mode) => launch(mode, "form")}
                onChooseCity={chooseServerCity}
              />
            )}
          </div>
          {/* Stays mounted so a chosen picture or pasted schedule text is not lost while switching. */}
          <div id="tour-fields" className="folded" hidden={panel !== "tour"}>
            <TourForm
              me={me}
              today={today}
              image={image}
              problem={tourProblem}
              fields={fields}
              onImage={chooseImage}
              onProblem={setTourProblem}
            />
          </div>
        </div>
        <CountryMap to={panel === "tour" ? null : mapCity(draft.destination, draft.country)} gap={gap} far />
      </section>
      <section className="tour" aria-labelledby="tour-title">
        <div className="band">
          <h2 id="tour-title">Lịch trình trên TikTok, đi thật có ổn không?</h2>
          <p>
            Chụp màn hình rồi gửi ảnh vào đây. App tìm từng địa điểm, tính đường đi, lùi giờ chỗ không kịp và báo chỗ đóng
            cửa. Không thích điểm nào thì đổi điểm đó. Tờ lịch của công ty tour cũng dùng được.
          </p>
          {tourExample}
          <button type="button" className="solid" onClick={sendPicture}>
            Gửi ảnh của bạn
          </button>
        </div>
      </section>
      <footer className="foot">
        <Link href="/trips">Chuyến của tôi</Link>
        <Link href="/favourites">Địa điểm yêu thích</Link>
        <Link href="/keys">Dùng key riêng</Link>
        <Link href="/privacy">Quyền riêng tư</Link>
      </footer>
    </main>
  );
}
