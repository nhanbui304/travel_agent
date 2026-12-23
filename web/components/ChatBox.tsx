"use client";

import Link from "next/link";
import { useEffect, useEffectEvent, useRef, useState, type ReactNode } from "react";
import type { Answer } from "@/lib/api";
import { dismissChange, type Change, type ChatMessage } from "@/lib/chat";
import { isKind, KINDS, kindOf } from "@/lib/spots";
import { formatKm, formatRating, httpsUrl, inPlan, nearestStop, photoUrl, type PlaceOption, type Trip } from "@/lib/trip";
import type { Chat } from "@/lib/useChat";
import { Close, Icon, Star } from "./icons";
import Photo from "./Photo";
import { mapsLink, searchLink } from "./PlaceDetails";

const EXAMPLES = ["Tìm quán gà nướng", "Ngày 2 nhẹ nhàng hơn", "Thay bữa tối ngày 1 bằng quán hải sản", "Thêm một quán cà phê vào chiều ngày 1"];
const STATUS = { applied: "Đã áp dụng", dismissed: "Đã bỏ qua" };

type Props = {
  tripId: string;
  trip: Trip;
  chat: Chat;
  open: boolean;
  onOpen: (open: boolean) => void;
  /** Shown instead of the conversation to people who cannot use the assistant on this trip. */
  closed?: ReactNode;
  /** The trip is being saved. */
  busy: boolean;
  onApply: (message: ChatMessage) => Promise<Answer<{ message: ChatMessage }>>;
  onAdd: (place: PlaceOption, day?: number) => void;
  /** Shows a place on the map. */
  onLook: (place: PlaceOption) => void;
};

function Proposal({ change, busy, onApply, onDismiss }: {
  change: Change;
  busy: boolean;
  onApply: () => void;
  onDismiss: () => void;
}) {
  return (
    <div className="chat-change">
      <ul>
        {change.items.map((item, index) => (
          <li key={index}>
            {item.label}
            {item.stops.length > 0 && (
              <ol>
                {item.stops.map((stop) => (
                  <li key={stop}>{stop}</li>
                ))}
              </ol>
            )}
          </li>
        ))}
      </ul>
      {change.status === "pending" ? (
        <div className="form-actions">
          <button type="button" className="solid" disabled={busy} onClick={onApply}>
            Áp dụng
          </button>
          <button type="button" className="quiet" disabled={busy} onClick={onDismiss}>
            Bỏ qua
          </button>
        </div>
      ) : (
        <p className="place-muted">{STATUS[change.status]}</p>
      )}
    </div>
  );
}

/** Places the assistant found. The person picks which of them go into the plan. */
function Found({ places, trip, busy, onAdd, onLook }: {
  places: NonNullable<ChatMessage["places"]>;
  trip: Trip;
  busy: boolean;
  onAdd: Props["onAdd"];
  onLook: Props["onLook"];
}) {
  return (
    <ul className="chat-places">
      {places.map((place) => {
        const near = nearestStop(trip, place);
        const planned = inPlan(trip, place);
        const link = place.source_url ? searchLink(place.name, place.address) : mapsLink({ ...place, title: place.name });
        const article = httpsUrl(place.source_url);
        return (
          <li key={place.place_id ?? place.name} className="option">
            <span className="option-photo">
              <Icon of={kindOf(place)} />
              <Photo className="photo-option" src={photoUrl(place.thumbnail, 192, 192)} />
            </span>
            <div>
              <h3>{place.name}</h3>
              <p className="option-facts">
                {isKind(place.category) && <span>{KINDS[place.category]}</span>}
                {place.rating !== undefined && (
                  <span>
                    <Star /> {formatRating(place.rating, place.reviews)}
                  </span>
                )}
              </p>
              {place.address && <p className="place-muted">{place.address}</p>}
              {place.source_url && (
                <p className="place-muted">{place.lat === undefined ? "Chưa có vị trí trên bản đồ" : "Vị trí trên bản đồ gần đúng"}</p>
              )}
              {!planned && near && <p className="place-muted">{`Cách ${near.name} (ngày ${near.day}) ${formatKm(near.km)}`}</p>}
            </div>
            <div className="chat-place-actions">
              {planned ? (
                <p className="chat-added">Đã có trong lịch</p>
              ) : (
                <button
                  type="button"
                  className="quiet"
                  aria-label={`Thêm ${place.name} vào lịch`}
                  disabled={busy}
                  onClick={() => onAdd(place, near?.day)}
                >
                  Thêm vào lịch
                </button>
              )}
              {place.lat !== undefined && place.lon !== undefined && (
                <button type="button" className="quiet" aria-label={`Xem ${place.name} trên bản đồ`} onClick={() => onLook(place)}>
                  Xem trên bản đồ
                </button>
              )}
              {link && (
                <a href={link} target="_blank" rel="noreferrer">
                  Ảnh, đánh giá trên Google Maps
                </a>
              )}
              {article && (
                <a href={article} target="_blank" rel="noreferrer">
                  Bài viết nhắc tới
                </a>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/** Three dots that jump one after another while the assistant writes. */
const Dots = () => (
  <span className="dots" aria-hidden="true">
    <i />
    <i />
    <i />
  </span>
);

/** The assistant floats over the bottom right corner and never moves the page. */
export default function ChatBox({ tripId, trip, chat, open, onOpen, closed, busy, onApply, onAdd, onLook }: Props) {
  const usable = closed === undefined;
  const { messages, left, text, setText, asking, problem, load, ask, settle } = chat;
  // How many messages there were when the box was last open.
  const [seen, setSeen] = useState<number | null>(null);
  const log = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);
  const loadNow = useEffectEvent(load);

  useEffect(() => {
    if (!open) return;
    (input.current ?? box.current)?.focus();
    // Loaded each time it opens, because others may have written something.
    if (usable) loadNow();
  }, [open, usable]);

  useEffect(() => {
    const box = log.current;
    if (!open || !box) return;
    // A list of places is read from its start, anything else from its end.
    const found = asking === null && !problem && messages?.at(-1)?.places?.length ? box.lastElementChild : null;
    box.scrollTo?.({ top: found instanceof HTMLElement ? found.offsetTop - box.offsetTop - 10 : box.scrollHeight });
  }, [open, messages, asking, problem]);

  const unread = seen !== null && (messages?.length ?? 0) > seen;
  const minimise = () => {
    setSeen(messages?.length ?? 0);
    onOpen(false);
    // The button only exists again after this render.
    setTimeout(() => launcher.current?.focus());
  };

  if (!open) {
    return (
      <button
        ref={launcher}
        type="button"
        className="chat-open"
        onClick={() => onOpen(true)}
      >
        {asking !== null && <Dots />}
        {asking !== null ? "Trợ lý đang trả lời…" : unread ? "Trợ lý đã trả lời" : "Hỏi trợ lý"}
      </button>
    );
  }
  return (
    <section
      ref={box}
      tabIndex={-1}
      className={`chat ${usable ? "" : "is-note"}`}
      aria-label="Trợ lý"
      onKeyDown={(event) => {
        if (event.key === "Escape") minimise();
      }}
    >
      <header>
        <h2>Trợ lý</h2>
        <button type="button" aria-label="Thu nhỏ trợ lý" onClick={minimise}>
          <Close />
        </button>
      </header>
      {!usable ? (
        <div className="chat-log">{closed}</div>
      ) : (
        <>
          <div className="chat-log" ref={log} role="log" aria-busy={asking !== null}>
            {messages === null && !problem && <p className="place-muted">Đang mở đoạn chat…</p>}
            {messages?.length === 0 && asking === null && (
              <div className="chat-hello">
                <p>Hỏi về một địa điểm, nhờ tìm quán, hoặc nhờ sửa lịch. Lịch chỉ đổi khi bạn bấm Áp dụng.</p>
                <ul>
                  {EXAMPLES.map((example) => (
                    <li key={example}>
                      <button type="button" className="quiet" onClick={() => {
                        setText(example);
                        input.current?.focus();
                      }}>
                        {example}
                      </button>
                    </li>
                  ))}
                </ul>
                <p className="place-muted">Ai sửa được chuyến này cũng đọc được đoạn chat.</p>
              </div>
            )}
            {messages?.map((message) => (
              <div key={message.id} className={`bubble ${message.role === "user" ? "is-user" : message.places?.length ? "has-places" : ""}`}>
                {message.role === "user" && !message.mine && <p className="place-muted">Người cùng chuyến</p>}
                <p>{message.content}</p>
                {message.places && message.places.length > 0 && (
                  <Found places={message.places} trip={trip} busy={busy} onAdd={onAdd} onLook={onLook} />
                )}
                {message.change && (
                  <Proposal
                    change={message.change}
                    busy={busy}
                    onApply={() => settle(onApply(message))}
                    onDismiss={() => settle(dismissChange(tripId, message.id))}
                  />
                )}
              </div>
            ))}
            {asking !== null && (
              <>
                <div className="bubble is-user">
                  <p>{asking}</p>
                </div>
                <div className="bubble is-typing">
                  <Dots />
                  <span className="sr-only">Trợ lý đang trả lời…</span>
                </div>
                <p className="chat-slow place-muted">Vẫn đang làm. Làm lại cả ngày có thể mất một phút.</p>
              </>
            )}
            {problem && (
              <p className="problem" role="alert">
                {problem}
              </p>
            )}
          </div>
          {left !== undefined && (
            <p className="chat-left">
              <span>{left ? `Còn ${left} lượt hỏi miễn phí hôm nay` : "Hôm nay hết lượt hỏi miễn phí, mai hỏi tiếp được"}</span>
              <Link href="/keys">Dùng key riêng</Link>
            </p>
          )}
          <form
            className="chat-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (asking === null) ask(text);
            }}
          >
            <textarea
              ref={input}
              rows={2}
              maxLength={2000}
              aria-label="Tin nhắn cho trợ lý"
              placeholder="Nhắn cho trợ lý"
              value={text}
              onChange={(event) => setText(event.target.value)}
              onKeyDown={(event) => {
                // While typing Vietnamese, Enter can belong to the input method.
                if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }}
            />
            <button type="submit" className="solid" disabled={asking !== null || !text.trim()}>
              Gửi
            </button>
          </form>
        </>
      )}
    </section>
  );
}
