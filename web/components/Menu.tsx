"use client";

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

export type MenuItem = { label: string; onSelect: () => void; disabled?: boolean };

/** Below the button, or above it when there is no room, and never off the screen. */
export function placeBy({ offsetWidth, offsetHeight, style }: HTMLElement, button: HTMLElement): void {
  const from = button.getBoundingClientRect();
  style.left = `${Math.max(8, Math.min(window.innerWidth - offsetWidth - 8, from.right - offsetWidth))}px`;
  const below = from.bottom + 4;
  const fits = below + offsetHeight <= window.innerHeight - 8;
  style.top = `${fits ? below : Math.max(8, from.top - offsetHeight - 4)}px`;
}

type Props = { label: string; items: MenuItem[]; disabled?: boolean; className?: string; children: ReactNode };

/** A button that opens a short list of actions over the page. */
export default function Menu({ label, items, disabled, className, children }: Props) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    if (!open || !button.current || !menu.current) return;
    // Outside the list, which would otherwise cut it off.
    placeBy(menu.current, button.current);
    menu.current.querySelector<HTMLButtonElement>("button:enabled")?.focus({ preventScroll: true });
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const outside = (event: Event) => {
      const target = event.target as Node;
      if (!menu.current?.contains(target) && !button.current?.contains(target)) setOpen(false);
    };
    // The keyboard keeps its place when a scroll closes the list.
    const close = (event: Event) => {
      if (menu.current?.contains(event.target as Node)) return;
      setOpen(false);
      button.current?.focus({ preventScroll: true });
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("scroll", close, true);
      window.removeEventListener("resize", close);
    };
  }, [open]);

  const back = () => {
    setOpen(false);
    button.current?.focus({ preventScroll: true });
  };

  return (
    <>
      <button
        ref={button}
        type="button"
        className={className}
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen(!open)}
      >
        {children}
      </button>
      {open &&
        createPortal(
          <div
            ref={menu}
            role="menu"
            aria-label={label}
            className="menu"
            onKeyDown={(event) => {
              const all = [...event.currentTarget.querySelectorAll<HTMLButtonElement>("button:enabled")];
              const at = all.indexOf(document.activeElement as HTMLButtonElement);
              const step = { ArrowDown: at + 1, ArrowUp: at - 1 + all.length, Home: 0, End: all.length - 1 }[event.key];
              if (step !== undefined) {
                event.preventDefault();
                all[step % all.length]?.focus();
              } else if (event.key === "Escape" || event.key === "Tab") {
                event.preventDefault();
                back();
              }
              event.stopPropagation();
            }}
          >
            {items.map((item) => (
              <button
                key={item.label}
                type="button"
                role="menuitem"
                disabled={item.disabled}
                onClick={() => {
                  back();
                  item.onSelect();
                }}
              >
                {item.label}
              </button>
            ))}
          </div>,
          document.body,
        )}
    </>
  );
}
