"use client";

import { useDroppable } from "@dnd-kit/core";
import { dayColor, type Day, type DaySelection } from "@/lib/trip";

type Props = { days: Day[]; selected: DaySelection; onSelect: (day: DaySelection) => void };

function DayTab({ day, index, selected, onSelect }: Props & { day: Day; index: number }) {
  // A stop can be dropped on a tab to move it to that day.
  const { setNodeRef, isOver } = useDroppable({ id: `tab-${day.day_number}` });
  return (
    <button
      ref={setNodeRef}
      type="button"
      className={isOver ? "is-over" : undefined}
      aria-pressed={selected === day.day_number}
      style={{ "--day": dayColor(index) } as React.CSSProperties}
      onClick={() => onSelect(day.day_number)}
    >
      Ngày {day.day_number}
    </button>
  );
}

export default function DayTabs(props: Props) {
  return (
    <nav className="day-tabs" aria-label="Chọn ngày">
      <button type="button" aria-pressed={props.selected === "all"} onClick={() => props.onSelect("all")}>
        Tất cả
      </button>
      {props.days.map((day, index) => (
        <DayTab key={day.day_number} {...props} day={day} index={index} />
      ))}
    </nav>
  );
}
