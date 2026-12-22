"use client";

import { useDraggable } from "@dnd-kit/core";
import { useEffect, useRef } from "react";
import { optionId } from "@/lib/dragPlaces";
import { isKind, KINDS, kindOf, sourceTitle, spotKey, type Kind, type Spot, type SpotSource } from "@/lib/spots";
import { formatKm, formatRating, photoUrl } from "@/lib/trip";
import Heart from "./Heart";
import { Close, Grip, Star } from "./icons";
import KindFilter from "./KindFilter";
import Photo from "./Photo";

type CardProps = {
  option: Spot;
  index: number;
  busy: boolean;
  readOnly: boolean;
  onAdd: () => void;
  hot: boolean;
  onHot: (key: string | null) => void;
};

function OptionCard({ option, index, busy, readOnly, onAdd, hot, onHot }: CardProps) {
  const card = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (hot && !card.current?.matches(":hover")) card.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [hot]);
  const off = busy || readOnly;
  const { setNodeRef, listeners, isDragging } = useDraggable({ id: optionId(index), disabled: off });
  return (
    <li
      ref={(element) => {
        setNodeRef(element);
        card.current = element;
      }}
      className={`option${isDragging ? " is-dragging" : ""}${off ? "" : " can-drag"}${hot ? " is-hot" : ""}`}
      onPointerEnter={(event) => event.pointerType === "mouse" && onHot(spotKey(option))}
      onPointerLeave={() => onHot(null)}
      // A finger scrolls the list, and drags only by the grip. The keyboard has the button.
      onPointerDown={(event) => {
        const byGrip = (event.target as Element).closest(".grip");
        if (event.pointerType === "mouse" || byGrip) listeners?.onPointerDown(event);
      }}
    >
      <Photo className="photo-option" src={photoUrl(option.thumbnail, 160, 160)} />
      <div>
        <h3>{option.name}</h3>
        <p className="option-facts">
          {isKind(option.category) && <span>{KINDS[option.category]}</span>}
          {option.rating !== undefined && (
            <span>
              <Star /> {formatRating(option.rating, option.reviews)}
            </span>
          )}
          {option.loved !== undefined && <span>{option.loved} người yêu thích</span>}
          {option.distance_km !== undefined && <span>Cách trung tâm {formatKm(option.distance_km)}</span>}
        </p>
        <div className="option-actions">
          {!readOnly && (
            <button type="button" className="quiet" aria-label={`Thêm ${option.name}`} disabled={busy} onClick={onAdd}>
              Thêm
            </button>
          )}
          <Heart place={option} />
        </div>
      </div>
      {!readOnly && (
        <span className="grip" aria-hidden="true">
          <Grip />
        </span>
      )}
    </li>
  );
}

type Props = {
  city: string;
  options: Spot[];
  /** The kinds there are, and those chosen; none chosen shows all. */
  kinds: Kind[];
  chosen: Kind[];
  onChoose: (chosen: Kind[]) => void;
  hot: string | null;
  onHot: (key: string | null) => void;
  open: boolean;
  busy: boolean;
  readOnly: boolean;
  onOpen: (open: boolean) => void;
  onAdd: (option: Spot) => void;
};

/** Other places worth a visit, on the right. They are dragged into the plan on the left. */
export default function Suggestions(props: Props) {
  const { city, options, kinds, chosen, onChoose, hot, onHot, open, busy, readOnly, onOpen, onAdd } = props;
  const box = useRef<HTMLElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const was = useRef(open);

  useEffect(() => {
    if (was.current === open) return;
    was.current = open;
    if (open) box.current?.focus({ preventScroll: true });
    // Not when something else took its place, such as the assistant or the question about the day.
    else if (document.activeElement === document.body) toggle.current?.focus({ preventScroll: true });
  }, [open]);

  const isShown = (option: Spot) => !chosen.length || chosen.includes(kindOf(option));
  const shown = options.filter(isShown);
  const sources = (["saved", "trip", "loved"] as SpotSource[]).filter((from) => shown.some((option) => option.from === from));

  if (!open) {
    if (!options.length) return null;
    return (
      <button ref={toggle} type="button" className="extras-open" aria-expanded={false} onClick={() => onOpen(true)}>
        Địa điểm khác ({shown.length})
      </button>
    );
  }
  return (
    <aside
      ref={box}
      className="extras"
      tabIndex={-1}
      aria-labelledby="extras-title"
      onKeyDown={(event) => event.key === "Escape" && onOpen(false)}
    >
      <header>
        <h2 id="extras-title">Địa điểm khác có thể ghé</h2>
        <button type="button" aria-label="Ẩn địa điểm khác" onClick={() => onOpen(false)}>
          <Close />
        </button>
      </header>
      <KindFilter className="is-list" kinds={kinds} chosen={chosen} onChange={onChoose} />
      {options.length === 0 ? (
        <p className="extras-hint">Bạn đã thêm hết các địa điểm ở đây vào lịch.</p>
      ) : shown.length === 0 ? (
        <p className="extras-hint">Ngoài lịch không còn chỗ nào thuộc loại này. Bấm lại nút lọc để xem các loại khác.</p>
      ) : (
        !readOnly && <p className="extras-hint by-drag">Kéo một chỗ sang lịch bên trái, hoặc bấm Thêm.</p>
      )}
      {sources.map((from) => (
        <section key={from}>
          {(sources.length > 1 || from !== "trip") && <h3>{sourceTitle(from, shown, city)}</h3>}
          <ul>
            {options.map(
              // The number is its place among all of them, which is how a dragged one is found again.
              (option, index) =>
                option.from === from &&
                isShown(option) && (
                  <OptionCard
                    key={spotKey(option)}
                    option={option}
                    index={index}
                    busy={busy}
                    readOnly={readOnly}
                    onAdd={() => onAdd(option)}
                    hot={hot === spotKey(option)}
                    onHot={onHot}
                  />
                ),
            )}
          </ul>
        </section>
      ))}
    </aside>
  );
}
