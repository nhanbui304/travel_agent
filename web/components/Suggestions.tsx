"use client";

import { useDraggable } from "@dnd-kit/core";
import { useEffect, useRef } from "react";
import { optionId } from "@/lib/dragPlaces";
import { searchNear } from "@/lib/nearby";
import { isKind, isNear, isOf, KINDS, sourceTitle, spotKey, type Kind, type Spot, type SpotSource } from "@/lib/spots";
import { parkingPath } from "@/lib/parking";
import { formatKm, formatRating, photoUrl } from "@/lib/trip";
import Heart from "./Heart";
import { Close, Grip, Icon, Star } from "./icons";
import KindFilter from "./KindFilter";
import Photo from "./Photo";
import Parking from "./Parking";
import PlaceDetails from "./PlaceDetails";

type CardProps = {
  city: string;
  option: Spot;
  index: number;
  busy: boolean;
  readOnly: boolean;
  savedOnly: boolean;
  onAdd: () => void;
  hot: boolean;
  onHot: (key: string | null) => void;
  /** Its details are shown, and its sign on the map. */
  open: boolean;
  onLook: (spot: Spot | null) => void;
  onMap: () => void;
};

function OptionCard({ city, option, index, busy, readOnly, savedOnly, onAdd, hot, onHot, open, onLook, onMap }: CardProps) {
  const card = useRef<HTMLLIElement>(null);
  const name = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if ((hot || open) && !card.current?.matches(":hover")) card.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [hot, open]);
  useEffect(() => {
    // Opened by its sign on the map, the keyboard goes on here.
    if (open && !card.current?.contains(document.activeElement)) name.current?.focus({ preventScroll: true });
  }, [open]);
  const off = busy || readOnly;
  const { setNodeRef, listeners, isDragging } = useDraggable({ id: optionId(index), disabled: off });
  const { place_id, category, rating, reviews, loved, distance_km, what, beside, lat, lon } = option;
  const onTheMap = lat !== undefined && lon !== undefined;
  // The position of a place from an article is only roughly right.
  const parking = isKind(category) && !option.source_url ? parkingPath({ ...option, city }) : null;
  return (
    <li
      ref={(element) => {
        setNodeRef(element);
        card.current = element;
      }}
      className={`option${isDragging ? " is-dragging" : ""}${off ? "" : " can-drag"}${hot ? " is-hot" : ""}${open ? " is-open" : ""}`}
      onPointerEnter={(event) => event.pointerType === "mouse" && onHot(spotKey(option))}
      onPointerLeave={() => onHot(null)}
      // A finger scrolls the list, and drags only by the grip. The keyboard has the button.
      onPointerDown={(event) => {
        const byGrip = (event.target as Element).closest(".grip");
        if (event.pointerType === "mouse" || byGrip) listeners?.onPointerDown(event);
      }}
    >
      <span className="option-photo">
        <Icon of={isKind(category) ? category : "sight"} />
        <Photo className="photo-option" src={photoUrl(option.thumbnail, 112, 112)} />
      </span>
      <div className="option-main">
        <h3>
          <button ref={name} type="button" aria-expanded={open} onClick={() => onLook(open ? null : option)}>
            {option.name}
          </button>
        </h3>
        <p className="option-facts">
          {(what || isKind(category)) && what !== option.name && <span>{what ?? KINDS[category as Kind]}</span>}
          {rating !== undefined && (
            <span>
              <Star /> {formatRating(rating, reviews)}
            </span>
          )}
          {loved !== undefined && <span>{loved} người yêu thích</span>}
          {distance_km !== undefined && <span>Cách trung tâm {formatKm(distance_km)}</span>}
          {beside && <span>Cách {beside.name} {formatKm(Math.max(0.1, beside.km))}</span>}
        </p>
      </div>
      <div className="option-actions">
        <Heart place={option} />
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
      {open && (
        <div className="option-more">
          {onTheMap && (
            <button type="button" className="quiet to-map" onClick={onMap}>
              Xem trên bản đồ
            </button>
          )}
          {!place_id && parking && <Parking key={parking} path={parking} savedOnly={savedOnly} />}
          {place_id ? (
            <PlaceDetails activity={{ ...option, id: spotKey(option), title: option.name }} savedOnly={savedOnly} />
          ) : (
            onTheMap && (
              <p className="place-links">
                <a href={searchNear(option.name, { lat, lon }, 17)} target="_blank" rel="noreferrer">
                  Xem ảnh, đánh giá trên Google Maps
                </a>
              </p>
            )
          )}
        </div>
      )}
    </li>
  );
}

type Props = {
  city: string;
  options: Spot[];
  kinds: Kind[];
  /** The kinds to show; none chosen shows all of the trip. */
  chosen: Kind[];
  onChoose: (chosen: Kind[]) => void;
  /** The middle of the map, to search from when it knows no such places. */
  center: { lat: number; lon: number } | null;
  hot: string | null;
  onHot: (key: string | null) => void;
  /** The one whose details are open. */
  looked: string | null;
  onLook: (spot: Spot | null) => void;
  /** Gets the list out of the way of the map. */
  onMap: () => void;
  open: boolean;
  busy: boolean;
  readOnly: boolean;
  /** Show only what is already known about places. */
  savedOnly: boolean;
  onOpen: (open: boolean) => void;
  onAdd: (option: Spot) => void;
};

/** Other places worth a visit, on the right. They are dragged into the plan on the left. */
export default function Suggestions(props: Props) {
  const { city, options, kinds, chosen, onChoose, center, hot, onHot, looked, onLook, onMap, open, busy, readOnly, savedOnly, onOpen, onAdd } = props;
  const box = useRef<HTMLElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const was = useRef(open);
  // It also opens by itself, and then takes nobody's place away.
  const pressed = useRef(false);

  useEffect(() => {
    if (was.current === open) return;
    was.current = open;
    if (open) {
      if (pressed.current) box.current?.focus({ preventScroll: true });
    }
    // Not when something else took its place, such as the assistant or the question about the day.
    else if (document.activeElement === document.body) toggle.current?.focus({ preventScroll: true });
    pressed.current = false;
  }, [open]);

  const isShown = (option: Spot) => (chosen.length ? isOf(option, chosen) : option.from !== "near") || spotKey(option) === looked;
  const shown = options.filter(isShown);
  const sources = (["near", "saved", "trip", "loved"] as SpotSource[]).filter((from) => shown.some((option) => option.from === from));
  const nearby = chosen.filter(isNear);

  if (!open) {
    if (!options.length && !nearby.length) return null;
    return (
      <button
        ref={toggle}
        type="button"
        className="extras-open"
        aria-expanded={false}
        onClick={() => {
          pressed.current = true;
          onOpen(true);
        }}
      >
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
      <div className="extras-list">
        {nearby.length > 0 && !options.some((option) => option.from === "near" && isOf(option, nearby) && spotKey(option) !== looked) ? (
          <p className="extras-hint">Bản đồ chưa ghi chỗ nào thuộc loại này ở khu đang xem. Dời bản đồ sang khu khác, hoặc tìm trên Google Maps.</p>
        ) : shown.length > 0 ? (
          !readOnly && <p className="extras-hint by-drag">Bấm để xem chi tiết, kéo sang trái để thêm vào lịch.</p>
        ) : options.length === 0 ? (
          <p className="extras-hint">Bạn đã thêm hết các địa điểm ở đây vào lịch.</p>
        ) : (
          <p className="extras-hint">Ngoài lịch không còn chỗ nào thuộc loại này. Bấm lại nút lọc để xem các loại khác.</p>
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
                      city={city}
                      key={spotKey(option)}
                      option={option}
                      index={index}
                      busy={busy}
                      readOnly={readOnly}
                      savedOnly={savedOnly}
                      onAdd={() => onAdd(option)}
                      hot={hot === spotKey(option)}
                      onHot={onHot}
                      open={looked === spotKey(option)}
                      onLook={onLook}
                      onMap={onMap}
                    />
                  ),
              )}
            </ul>
          </section>
        ))}
        {nearby.length > 0 && (
          <p className="extras-hint extras-source">
            {center &&
              nearby.map((kind) => (
                <a key={kind} href={searchNear(KINDS[kind], center, 15)} target="_blank" rel="noreferrer">
                  Tìm {KINDS[kind].toLowerCase()} trên Google Maps
                </a>
              ))}
            Các chỗ quanh đây lấy từ OpenStreetMap nên chưa có giá và đánh giá.
          </p>
        )}
      </div>
    </aside>
  );
}
