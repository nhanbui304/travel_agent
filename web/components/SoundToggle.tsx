"use client";

import { toggleSound, useSound } from "@/lib/sound";
import { Speaker } from "./icons";

/** With `words` it says what a click does; without, it is an icon whose state is told to screen readers. */
export default function SoundToggle({ words }: { words?: boolean }) {
  const on = useSound();
  const action = on ? "Tắt tiếng" : "Bật tiếng";
  const state = words ? {} : { "aria-pressed": on, "aria-label": "Tiếng hiệu ứng", title: action };
  return (
    <button type="button" className="sound" onClick={toggleSound} {...state}>
      <Speaker on={on} />
      {words && <span>{action}</span>}
    </button>
  );
}
