import { useEffect, useRef } from "react";

export const reducedMotion = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

/** Makes an element jump once when its value changes, so a new number is noticed. */
export function useFlash<Element extends HTMLElement>(value: unknown) {
  const ref = useRef<Element>(null);
  const last = useRef(value);
  useEffect(() => {
    if (last.current === value) return;
    last.current = value;
    if (reducedMotion()) return;
    ref.current?.animate?.([{ transform: "scale(1.4)" }, { transform: "none" }], {
      duration: 450,
      easing: "cubic-bezier(.16,1,.3,1)",
    });
  }, [value]);
  return ref;
}
