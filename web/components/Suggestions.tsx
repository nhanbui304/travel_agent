"use client";

import { useDraggable } from "@dnd-kit/core";
import { useEffect, useRef } from "react";
import { optionId } from "@/lib/dragPlaces";
import { formatKm, formatRating, photoUrl, type PlaceOption } from "@/lib/trip";
import { Close, Grip, Star } from "./icons";
import Photo from "./Photo";

export const KINDS: Record<string, string> = { food: "Quán ăn", cafe: "Quán cà phê", sight: "Tham quan" };

type CardProps = {
  option: PlaceOption;
  index: number;
  busy: boolean;
  readOnly: boolean;
  onAdd: () => void;
};

function OptionCard({ option, index, busy, readOnly, onAdd }: CardProps) {
  const off = busy || readOnly;
  const { setNodeRef, listeners, isDragging } = useDraggable({ id: optionId(index), disabled: off });
  return (
    <li
      ref={setNodeRef}
      className={`option${isDragging ? " is-dragging" : ""}${off ? "" : " can-drag"}`}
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
          {option.category && KINDS[option.category] && <span>{KINDS[option.category]}</span>}
          {option.rating !== undefined && (
            <span>
              <Star /> {formatRating(option.rating, option.reviews)}
            </span>
          )}
          {option.distance_km !== undefined && <span>Cách trung tâm {formatKm(option.distance_km)}</span>}
        </p>
        {!readOnly && (
          <button type="button" className="quiet" aria-label={`Thêm ${option.name}`} disabled={busy} onClick={onAdd}>
            Thêm
          </button>
        )}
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
  options: PlaceOption[];
  open: boolean;
  busy: boolean;
  readOnly: boolean;
  onOpen: (open: boolean) => void;
  onAdd: (option: PlaceOption) => void;
};

/** Other places worth a visit, on the right. They are dragged into the plan on the left. */
export default function Suggestions({ options, open, busy, readOnly, onOpen, onAdd }: Props) {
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

  if (!open) {
    if (!options.length) return null;
    return (
      <button ref={toggle} type="button" className="extras-open" aria-expanded={false} onClick={() => onOpen(true)}>
        Địa điểm khác ({options.length})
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
      {options.length === 0 ? (
        <p className="extras-hint">Bạn đã thêm hết các địa điểm ở đây vào lịch.</p>
      ) : (
        !readOnly && <p className="extras-hint by-drag">Kéo một chỗ sang lịch bên trái, hoặc bấm Thêm.</p>
      )}
      <ul>
        {options.map((option, index) => (
          <OptionCard
            key={option.place_id ?? option.name}
            option={option}
            index={index}
            busy={busy}
            readOnly={readOnly}
            onAdd={() => onAdd(option)}
          />
        ))}
      </ul>
    </aside>
  );
}
