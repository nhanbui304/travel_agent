"use client";

import { useSortable } from "@dnd-kit/sortable";
import type { ReactNode } from "react";
import type { Mark } from "@/lib/extras";
import { priceLines, type Money } from "@/lib/money";
import { formatRating, mealName, photoUrl, placeName, planText, type Activity } from "@/lib/trip";
import { useFlash } from "@/lib/useFlash";
import { Dots, Grip, Star } from "./icons";
import Menu, { type MenuItem } from "./Menu";
import Photo from "./Photo";

type Props = {
  activity: Activity;
  order: number;
  money: Money;
  open: boolean;
  /** Pointed at here or on the map. */
  hot: boolean;
  disabled: boolean;
  readOnly: boolean;
  /** Say so when this stop is missing from a map that shows the others. */
  offMap: boolean;
  moves: MenuItem[];
  /** Bookings made for this stop. */
  marks?: Mark[];
  onBooking?: (id: string) => void;
  onToggle: () => void;
  onHot: (hot: boolean) => void;
  /** What an open stop shows. */
  children?: ReactNode;
};

export default function StopRow({ activity, order, money, open, hot, disabled, readOnly, offMap, moves, marks = [], onBooking, onToggle, onHot, children }: Props) {
  const { setNodeRef, setActivatorNodeRef, listeners, attributes, isDragging, isOver, activeIndex, index } =
    useSortable({ id: activity.id, disabled: { draggable: disabled || readOnly } });
  // Coming from above in the same day it lands after this stop, otherwise before it.
  const line = isOver && !isDragging ? (activeIndex >= 0 && activeIndex < index ? " drop-after" : " drop-before") : "";
  const plate = useFlash<HTMLSpanElement>(order);

  const name = placeName(activity);
  const plan = planText(activity);
  // Shown on a closed card too when it is more than a sentence around the name.
  const plainPlan = plan && !plan.toLocaleLowerCase("vi").includes(name.toLocaleLowerCase("vi")) ? plan : undefined;
  const price = priceLines(activity.price_min, activity.price_max, money);
  const meal = Boolean(activity.is_meal);
  // Said out loud rather than left out, so nobody takes it for free. A booking has the real price.
  const unpriced = !price && Boolean(activity.place_id || activity.category || meal) && !marks.some(({ item }) => item.amount !== undefined);
  const info = (
    <>
      {meal && <p className="stop-kind">{mealName(activity.start_time)}</p>}
      <p className="stop-facts">
        {activity.rating !== undefined && (
          <span>
            <Star />
            <span className="sr-only">Đánh giá</span>
            {formatRating(activity.rating, activity.reviews)}
          </span>
        )}
        {price && (
          <span className="stop-price">
            <span>{price.main}</span>
            {price.vnd && <small>{price.vnd}</small>}
          </span>
        )}
        {unpriced && <span className="stop-unpriced">Chưa rõ giá</span>}
        {activity.must && <span className="stop-must">Phải đi</span>}
        {activity.locked && <span>Đã khóa giờ</span>}
        {offMap && <span className="stop-off">Chưa có vị trí trên bản đồ</span>}
        {marks.map(({ item, text, moved }) => (
          <button
            key={item.id}
            type="button"
            className={`booked${moved ? " is-moved" : ""}${item.pending ? " is-pending" : ""}`}
            title={moved ? "Đặt cho ngày khác với ngày của điểm này" : undefined}
            onClick={() => onBooking?.(item.id)}
          >
            {text}
          </button>
        ))}
      </p>
      {plan && (open || plainPlan) && <p className="stop-plan">{plan}</p>}
      {activity.note && <p className="stop-note">{activity.note}</p>}
    </>
  );

  return (
    <article
      ref={setNodeRef}
      data-stop={activity.id}
      className={`stop${meal ? " is-meal" : ""}${open ? " is-open" : ""}${hot ? " is-hot" : ""}${isDragging ? " is-dragging" : ""}${line}`}
      onPointerEnter={(event) => event.pointerType === "mouse" && onHot(true)}
      onPointerLeave={() => onHot(false)}
      onFocus={() => onHot(true)}
      onBlur={() => onHot(false)}
    >
      <span ref={plate} className="plate" aria-hidden="true">
        {order}
      </span>
      <div className="stop-card">
        <div className="stop-head">
          {activity.start_time && <time>{activity.start_time}</time>}
          <h3>
            <button type="button" className="stop-name" aria-expanded={open} onClick={onToggle}>
              {name}
            </button>
          </h3>
          {!readOnly && (
            <span className="stop-tools">
              <Menu label={`Dời ${name}`} items={moves} disabled={disabled}>
                <Dots />
              </Menu>
              <button
                ref={setActivatorNodeRef}
                type="button"
                className="grip"
                {...attributes}
                {...listeners}
                aria-label={`Kéo để dời ${name}`}
              >
                <Grip />
              </button>
            </span>
          )}
        </div>
        {meal || !open ? (
          <div className="stop-meal">
            <div>{info}</div>
            <Photo className="photo-small" src={photoUrl(activity.thumbnail, 144, 144)} />
          </div>
        ) : (
          <>
            <Photo className="photo-large" src={photoUrl(activity.thumbnail, 840, 380)} />
            {info}
          </>
        )}
        {children}
      </div>
    </article>
  );
}

/** What follows the pointer while a stop is being moved. */
export function StopGhost({ activity, order, low }: { activity: Activity; order: number; low: boolean }) {
  return (
    <div className={`ghost${activity.is_meal ? " is-meal" : ""}${low ? " is-low" : ""}`}>
      <span className="plate">{order}</span>
      {placeName(activity)}
    </div>
  );
}
