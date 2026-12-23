"use client";

import { useId, useRef } from "react";
import { KINDS, type Kind } from "@/lib/spots";
import { Check, Icon } from "./icons";
import { placeBy } from "./Menu";

type Props = {
  kinds: Kind[];
  /** None chosen shows all of the trip. */
  chosen: Kind[];
  onChange: (chosen: Kind[]) => void;
  /** How many other places there are in the list. */
  count: number;
  onList: () => void;
};

/** On a phone: one button for all kinds of places, instead of the row of icons over the map. */
export default function KindPicker({ kinds, chosen, onChange, count, onList }: Props) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [only] = chosen;
  const label = !chosen.length ? "Địa điểm" : chosen.length === 1 ? KINDS[only] : `${chosen.length} loại`;
  const close = () => list.current?.hidePopover?.();
  return (
    <>
      <button ref={button} type="button" className={chosen.length ? "kind-pick is-on" : "kind-pick"} popoverTarget={id}>
        <Icon of={chosen.length === 1 ? only : "sight"} />
        {label}
      </button>
      <div
        ref={list}
        id={id}
        popover="auto"
        className="kind-list"
        onToggle={(event) => {
          if (event.newState === "open" && button.current) placeBy(event.currentTarget, button.current);
        }}
      >
        <fieldset>
          <legend>Hiện trên bản đồ</legend>
          {kinds.map((kind) => {
            const on = chosen.includes(kind);
            return (
              <label key={kind}>
                <input
                  type="checkbox"
                  checked={on}
                  onChange={() => onChange(on ? chosen.filter((other) => other !== kind) : [...chosen, kind])}
                />
                <Icon of={kind} />
                <span>{KINDS[kind]}</span>
                {on && <Check />}
              </label>
            );
          })}
        </fieldset>
        <div className="kind-list-end">
          {chosen.length > 0 && (
            <button type="button" className="quiet" onClick={() => onChange([])}>
              Bỏ chọn
            </button>
          )}
          <button
            type="button"
            className="solid"
            onClick={() => {
              close();
              onList();
            }}
          >
            {chosen.length ? "Xem danh sách" : `Gợi ý khác (${count})`}
          </button>
        </div>
      </div>
    </>
  );
}
