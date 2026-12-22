"use client";

import { useSortable } from "@dnd-kit/sortable";
import { extraDescription, formatPrice, formatRating, httpsUrl, type Activity } from "@/lib/trip";

export function StopFace({ activity, order }: { activity: Activity; order: number }) {
  const photo = httpsUrl(activity.thumbnail);
  const description = extraDescription(activity);
  const price = formatPrice(activity.price_min, activity.price_max);
  return (
    <>
      <span className="stop-time">
        {activity.start_time ?? ""}
        {activity.locked && <span className="stop-lock">Đã khóa</span>}
      </span>
      <span className="stop-number" aria-hidden="true">
        {order}
      </span>
      <span className="stop-body">
        <span className="stop-title">{activity.title}</span>
        {description && <span className="stop-text">{description}</span>}
        {(activity.rating !== undefined || price) && (
          <span className="stop-facts">
            {activity.rating !== undefined && (
              <span>★ {formatRating(activity.rating, activity.reviews)}</span>
            )}
            {price && <span>{price}</span>}
          </span>
        )}
        {activity.note && <span className="stop-note">{activity.note}</span>}
      </span>
      {photo && (
        // Google serves these at thumbnail size already.
        // eslint-disable-next-line @next/next/no-img-element
        <img
          className="stop-photo"
          src={photo}
          alt=""
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={(event) => event.currentTarget.remove()}
        />
      )}
    </>
  );
}

type Props = {
  activity: Activity;
  order: number;
  open: boolean;
  disabled: boolean;
  readOnly: boolean;
  onToggle: () => void;
};

export default function StopRow({ activity, order, open, disabled, readOnly, onToggle }: Props) {
  const { setNodeRef, setActivatorNodeRef, listeners, attributes, isDragging, isOver, activeIndex, index } =
    useSortable({ id: activity.id, disabled: { draggable: disabled || readOnly } });
  // Coming from above in the same day it lands after this stop, otherwise before it.
  const line = isOver && !isDragging ? (activeIndex >= 0 && activeIndex < index ? " drop-after" : " drop-before") : "";
  return (
    <div ref={setNodeRef} className={`stop-row${line}${isDragging ? " is-dragging" : ""}`}>
      {!readOnly && (
        <button
          ref={setActivatorNodeRef}
          type="button"
          className="grip"
          {...attributes}
          {...listeners}
          aria-label={`Kéo để dời ${activity.title}`}
        >
          <svg width="10" height="16" viewBox="0 0 10 16" aria-hidden="true">
            {[2, 8, 14].flatMap((y) => [2, 8].map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r="1.5" />))}
          </svg>
        </button>
      )}
      <button
        type="button"
        className="stop"
        data-stop={activity.id}
        aria-expanded={open}
        onClick={onToggle}
      >
        <StopFace activity={activity} order={order} />
      </button>
    </div>
  );
}
