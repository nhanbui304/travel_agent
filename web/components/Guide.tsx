"use client";

import "@/app/guide.css";
import Link from "next/link";
import { useEffect, useEffectEvent, useRef, useState, type CSSProperties } from "react";
import { pops, whoosh } from "@/lib/sound";
import { dayColor } from "@/lib/trip";
import { reducedMotion } from "@/lib/useFlash";

export type GuideStop = {
  title: string;
  text: string;
  /** What it is about, as a CSS selector. */
  at: string;
  /** Only the part above this element can be seen. */
  above?: string;
  /** A hand that shows what to do there. */
  hand?: { does: "tap" | "drag"; at: string };
  /** Something to say to the assistant, written out letter by letter. */
  says?: string;
  /** Brings the page in the right state. */
  arrive: () => void;
};

type Point = { x: number; y: number };
type Box = { left: number; top: number; right: number; bottom: number };

/** Room between what is lit and its sign. The car stops here. */
const GAP = 58;
const EDGE = 12;
const EASE = "cubic-bezier(.6, 0, .2, 1)";
const within = (value: number, low: number, high: number) => Math.max(low, Math.min(value, high));
const middle = (box: Box): Point => ({ x: (box.left + box.right) / 2, y: (box.top + box.bottom) / 2 });

function boxOf(stop: GuideStop): Box | null {
  const found = document.querySelector(stop.at)?.getBoundingClientRect();
  if (!found) return null;
  const end = stop.above ? document.querySelector(stop.above)?.getBoundingClientRect().top : undefined;
  return {
    left: Math.max(4, found.left - 6),
    top: Math.max(4, found.top - 6),
    right: Math.min(window.innerWidth - 4, found.right + 6),
    bottom: Math.min(window.innerHeight - 4, found.bottom + 6, (end ?? Infinity) - 4),
  };
}

/** Where the sign stands, and where the car stops in front of it. */
function placeSign(box: Box | null, width: number, height: number): { sign: Point; car: Point } {
  const { innerWidth: w, innerHeight: h } = window;
  if (!box) {
    const sign = { x: (w - width) / 2, y: Math.max(EDGE, (h - height) / 2 - 30) };
    return { sign, car: { x: w / 2, y: Math.min(h - 24, sign.y + height + 46) } };
  }
  const at = middle(box);
  const x = within(at.x - width / 2, EDGE, w - width - EDGE);
  const y = within(at.y - height / 2, EDGE, h - height - EDGE);
  const carX = within(at.x, 40, w - 40);
  const carY = within(at.y, 40, h - 40);
  const needed = height + GAP + EDGE;
  if (h - box.bottom >= needed) return { sign: { x, y: box.bottom + GAP }, car: { x: carX, y: box.bottom + GAP / 2 } };
  if (box.top >= needed) return { sign: { x, y: box.top - GAP - height }, car: { x: carX, y: box.top - GAP / 2 } };
  if (w - box.right >= width + GAP + EDGE) return { sign: { x: box.right + GAP, y }, car: { x: box.right + GAP / 2, y: carY } };
  if (box.left >= width + GAP + EDGE) return { sign: { x: box.left - GAP - width, y }, car: { x: box.left - GAP / 2, y: carY } };
  // Something as big as the map on a phone has it inside.
  const inside = Math.max(EDGE, box.bottom - height - EDGE);
  return { sign: { x, y: inside }, car: { x: carX, y: Math.max(24, inside - GAP / 2) } };
}

/** A road with one bend, which leans towards the middle of the screen. */
function roadBetween(from: Point, to: Point): string {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const long = Math.hypot(dx, dy) || 1;
  const bend = Math.min(130, long * 0.24);
  const centre = { x: window.innerWidth / 2 - (from.x + to.x) / 2, y: window.innerHeight / 2 - (from.y + to.y) / 2 };
  const side = -dy * centre.x + dx * centre.y < 0 ? -1 : 1;
  const out = { x: ((-dy * side) / long) * bend, y: ((dx * side) / long) * bend };
  const point = (part: number) => `${(from.x + dx * part + out.x).toFixed(1)} ${(from.y + dy * part + out.y).toFixed(1)}`;
  return `M${from.x.toFixed(1)} ${from.y.toFixed(1)}C${point(0.3)} ${point(0.7)} ${to.x.toFixed(1)} ${to.y.toFixed(1)}`;
}

const Car = () => (
  <svg aria-hidden="true" width="92" height="30" viewBox="0 0 92 30">
    <defs>
      <linearGradient id="guide-beam">
        <stop offset="0" stopColor="#FFE58A" stopOpacity=".85" />
        <stop offset="1" stopColor="#FFE58A" stopOpacity="0" />
      </linearGradient>
    </defs>
    <path d="M44 8 92 0V30L44 22Z" fill="url(#guide-beam)" />
    <rect x="1" y="4" width="46" height="22" rx="7" fill="#C8202B" stroke="#fff" strokeWidth="2" />
    <rect x="13" y="7.5" width="18" height="15" rx="3" fill="#E9525B" />
    <path d="M32 7.500h3.500q2.5 7.5 0 15H32zM12 8.500H9.500q-1.5 6.5 0 13H12z" fill="#14202B" />
    <path d="M44 8.500v3M44 18.500v3" stroke="#FFF3C2" strokeWidth="2.5" strokeLinecap="round" />
  </svg>
);

const Hand = () => (
  <svg aria-hidden="true" width="40" height="44" viewBox="0 0 40 44">
    <path
      d="M13 24V7.500a3.5 3.5 0 0 1 7 0V19l11 2.400c3 .7 5 3 4.6 6.200L34 37c-.6 3.6-3 5.5-6.5 5.500h-7c-3 0-5-1-6.8-3.400L5.5 28.500c-2.2-3.2 1.6-6.5 4.5-4z"
      fill="#fff"
      stroke="#14202B"
      strokeWidth="2.6"
      strokeLinejoin="round"
    />
  </svg>
);

/** Plates like the pins of the map, falling once at the end. */
const Rain = () => (
  <div className="guide-rain" aria-hidden="true">
    {Array.from({ length: 18 }, (_, n) => (
      <span
        key={n}
        className={`plate${n % 4 === 3 ? " is-meal" : ""}`}
        style={
          {
            "--day": dayColor(n),
            "--size": `${24 + ((n * 7) % 4) * 6}px`,
            "--turn": `${((n * 67) % 90) - 45}deg`,
            left: `${(n * 61 + 4) % 97}%`,
            animationDelay: `${((n * 37) % 11) * 0.09}s`,
          } as CSSProperties
        }
      >
        {(n % 6) + 1}
      </span>
    ))}
  </div>
);

type Props = {
  welcome: { title: string; text: string };
  stops: GuideStop[];
  /** `go` leads to another page, `stay` closes the guide. */
  goodbye: { title: string; text: string; go?: { label: string; href: string }; stay: string };
  onClose: () => void;
};

/** Drives over the page from one thing to the next. A road sign says what each of them is for. */
export default function Guide({ welcome, stops, goodbye, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const light = useRef<HTMLDivElement>(null);
  const hand = useRef<HTMLDivElement>(null);
  const sign = useRef<HTMLDivElement>(null);
  const car = useRef<HTMLDivElement>(null);
  const roads = useRef<SVGSVGElement>(null);
  /** Where the car stands. */
  const parked = useRef<Point | null>(null);
  /** What is lit one after another: only what is on the page. Known once the drive begins. */
  const [route, setRoute] = useState<string[]>([]);
  // -1 is the welcome, and after the last stop comes the goodbye.
  const [index, setIndex] = useState(-1);
  const at = route[index] as string | undefined;
  const stop = stops.find((candidate) => candidate.at === at);
  const over = index >= 0 && index >= route.length;
  const close = () => dialog.current?.close();

  useEffect(() => dialog.current?.showModal(), []);

  const arrive = useEffectEvent(() => stop?.arrive());
  const boxNow = useEffectEvent(() => stop && boxOf(stop));
  const lay = useEffectEvent((from: Point, drive: boolean): Point => {
    const board = sign.current!;
    const box = boxNow() ?? null;
    const { sign: stand, car: to } = placeSign(box, board.offsetWidth, board.offsetHeight);
    const time = !drive || reducedMotion() ? 0 : within(500 + Math.hypot(to.x - from.x, to.y - from.y) * 0.55, 650, 1200);
    dialog.current!.style.setProperty("--time", `${time}ms`);

    board.style.left = `${stand.x}px`;
    board.style.top = `${stand.y}px`;
    board.dataset.ready = "";

    const lit = box ?? { left: to.x, right: to.x, top: to.y, bottom: to.y };
    Object.assign(light.current!.style, {
      left: `${lit.left}px`,
      top: `${lit.top}px`,
      width: `${lit.right - lit.left}px`,
      height: `${lit.bottom - lit.top}px`,
    });
    light.current!.dataset.on = String(box !== null);

    const pointed = stop?.hand && document.querySelector(stop.hand.at)?.getBoundingClientRect();
    hand.current!.dataset.does = pointed ? stop.hand!.does : "";
    if (pointed) {
      hand.current!.style.left = `${pointed.left + pointed.width / 2}px`;
      hand.current!.style.top = `${pointed.top + pointed.height / 2}px`;
    }

    // The road is not painted over what the sign is about.
    const cut = roads.current!.querySelector("rect")!;
    cut.setAttribute("x", `${lit.left}`);
    cut.setAttribute("y", `${lit.top}`);
    cut.setAttribute("width", `${lit.right - lit.left}`);
    cut.setAttribute("height", `${Math.max(0, lit.bottom - lit.top)}`);

    const road = roadBetween(from, to);
    roads.current!.querySelectorAll("path").forEach((path) => path.setAttribute("d", road));
    car.current!.style.offsetPath = `path("${road}")`;
    if (drive && time) {
      const options = { duration: time, easing: EASE };
      car.current!.animate?.([{ offsetDistance: "0%" }, { offsetDistance: "100%" }], options);
      // The road is a little ahead of the car.
      roads.current!
        .querySelector("mask path")
        ?.animate?.([{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], { ...options, duration: time * 0.8 });
      cut.animate?.([{ opacity: 0 }, { opacity: 0, offset: 0.8 }, { opacity: 1 }], { duration: time * 1.2 });
      whoosh(time / 1000);
      if (over) pops(8);
    }
    return to;
  });

  useEffect(() => {
    arrive();
    const from = parked.current ?? { x: -60, y: window.innerHeight * 0.8 };
    let frame = 0;
    let seen = "";
    let still = 0;
    let driving = false;
    let shown: Element | null = null;
    // The page may still be moving, and the window can change its size at any time.
    const look = () => {
      frame = requestAnimationFrame(look);
      const target = at ? document.querySelector(at) : null;
      if (target && target !== shown) {
        shown = target;
        if (target.closest(".trip-list")) target.scrollIntoView({ block: "center" });
      }
      const board = sign.current;
      if (!board) return;
      const now = JSON.stringify([
        boxNow(),
        window.innerWidth,
        window.innerHeight,
        board.offsetWidth,
        board.offsetHeight,
      ]);
      still = now === seen ? still + 1 : 0;
      seen = now;
      if (still !== 3) return;
      parked.current = lay(from, !driving);
      driving = true;
    };
    look();
    return () => cancelAnimationFrame(frame);
  }, [at, index]);

  // The sign of each stop is a new one, so the keyboard goes on from its main button.
  useEffect(() => sign.current?.querySelector<HTMLElement>("[data-next]")?.focus({ preventScroll: true }), [index]);

  const start = () => {
    setRoute(stops.map((candidate) => candidate.at).filter((candidate) => document.querySelector(candidate)));
    setIndex(0);
  };
  const { title, text } = stop ?? (over ? goodbye : welcome);

  return (
    <dialog ref={dialog} className="guide" aria-labelledby="guide-title" onClose={onClose}>
      <div ref={light} className="guide-light" />
      <svg ref={roads} className="guide-road" aria-hidden="true">
        <mask id="guide-paved" maskUnits="userSpaceOnUse" x="0" y="0" width="100%" height="100%">
          <path pathLength="1" />
          <rect rx="14" />
        </mask>
        <g mask="url(#guide-paved)">
          <path className="guide-asphalt" />
          <path className="guide-line" />
        </g>
      </svg>
      <div ref={car} className="guide-car">
        <Car />
      </div>
      <div ref={hand} className="guide-hand">
        <Hand />
      </div>
      {over && <Rain />}
      <div key={index} ref={sign} className={`guide-sign${stop ? "" : " is-big"}`}>
        <div className="guide-board">
          <h2 id="guide-title">{title}</h2>
          <p>{text}</p>
          {stop?.says && (
            <p className="guide-says">
              <span className="sr-only">Ví dụ: {stop.says}</span>
              <span aria-hidden="true">
                {[...stop.says].map((letter, n) => (
                  <span key={n} style={{ "--n": n } as CSSProperties}>
                    {letter}
                  </span>
                ))}
              </span>
            </p>
          )}
          {stop && (
            <p className="guide-way">
              <span className="sr-only">{`Chặng ${index + 1} trên ${route.length}`}</span>
              {route.map((passed, n) => (
                <span key={passed} data-passed={n <= index || undefined} />
              ))}
            </p>
          )}
          <div className="guide-actions">
            {over ? (
              <>
                {goodbye.go && (
                  <Link href={goodbye.go.href} className="guide-go" data-next>
                    {goodbye.go.label}
                  </Link>
                )}
                <button type="button" {...(goodbye.go ? {} : { className: "guide-go", "data-next": true })} onClick={close}>
                  {goodbye.stay}
                </button>
              </>
            ) : stop ? (
              <>
                <button type="button" className="guide-go" data-next onClick={() => setIndex(index + 1)}>
                  Tiếp
                </button>
                {index > 0 && (
                  <button type="button" onClick={() => setIndex(index - 1)}>
                    Quay lại
                  </button>
                )}
                <button type="button" className="guide-skip" onClick={close}>
                  Bỏ qua
                </button>
              </>
            ) : (
              <>
                <button type="button" className="guide-go" data-next onClick={start}>
                  Đi thôi
                </button>
                <button type="button" onClick={close}>
                  Để sau
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </dialog>
  );
}
