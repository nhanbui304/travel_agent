"use client";

import { useId, useRef } from "react";
import { FONTS, setLook, SIZES, THEMES, useLook } from "@/lib/look";
import { placeBy } from "./Menu";

const ORDER = ["small", "normal", "large", "huge"] as const;
const WAYS = Object.keys(THEMES) as (keyof typeof THEMES)[];
const LETTERS = Object.keys(FONTS) as (keyof typeof FONTS)[];

/** For the menu of a trip on a phone, where the button itself is not shown. The heading of the site has one too. */
export function openLook() {
  const look = document.querySelector<HTMLElement>(".trip .look");
  look?.showPopover();
  look?.querySelector<HTMLInputElement>("input:checked")?.focus();
}

/** A button that opens light or dark, the size and the lettering of the text. The page behind shows each choice at once. */
export default function TextLook() {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const size = useLook("size");
  const font = useLook("font");
  const theme = useLook("theme");
  return (
    <>
      <button ref={button} type="button" className="look-open" aria-label="Giao diện và cỡ chữ" title="Giao diện và cỡ chữ" popoverTarget={id}>
        Aa
      </button>
      <div
        id={id}
        popover="auto"
        className="look"
        onToggle={(event) => {
          if (event.newState === "open" && button.current) placeBy(event.currentTarget, button.current);
        }}
      >
        <fieldset className="look-ways">
          <legend>Giao diện</legend>
          {WAYS.map((key) => (
            <label key={key}>
              <input type="radio" name={`${id}theme`} checked={theme === key} onChange={() => setLook("theme", key)} />
              {THEMES[key]}
            </label>
          ))}
        </fieldset>
        <fieldset className="look-sizes">
          <legend>Cỡ chữ</legend>
          {ORDER.map((key) => (
            <label key={key} data-size={key}>
              <input type="radio" name={`${id}size`} checked={size === key} onChange={() => setLook("size", key)} />
              <span aria-hidden="true">A</span>
              {SIZES[key]}
            </label>
          ))}
        </fieldset>
        <fieldset className="look-fonts">
          <legend>Kiểu chữ</legend>
          {LETTERS.map((key) => (
            <label key={key} data-font={key}>
              <input type="radio" name={`${id}font`} checked={font === key} onChange={() => setLook("font", key)} />
              {FONTS[key]}
            </label>
          ))}
        </fieldset>
      </div>
    </>
  );
}
