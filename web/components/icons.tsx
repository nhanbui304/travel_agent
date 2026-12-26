import type { Sky } from "@/lib/weather";

// Drawn here so that every icon has the same weight. All of them are decoration next to a label.
const base = { "aria-hidden": true, focusable: false } as const;

/** The logo: a road sign with a turn arrow. */
export const Mark = ({ size = 28 }: { size?: number }) => (
  <svg {...base} className="mark" width={size} height={size} viewBox="0 0 30 30">
    <rect width="30" height="30" rx="7" fill="currentColor" />
    <path d="M9 24V15a4 4 0 0 1 4-4h8M16.5 5.5 22 11l-5.5 5.5" fill="none" stroke="var(--mark-line, #fff)" strokeWidth="3.4" />
  </svg>
);
export const Star = () => (
  <svg {...base} className="star" width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
    <path d="M12 1.8l3.1 6.6 7.2.9-5.3 5 1.4 7.1L12 17.9l-6.4 3.5L7 14.3l-5.3-5 7.2-.9z" />
  </svg>
);
export const Dots = () => (
  <svg {...base} width="18" height="18" viewBox="0 0 18 18" fill="currentColor">
    <circle cx="3" cy="9" r="1.9" />
    <circle cx="9" cy="9" r="1.9" />
    <circle cx="15" cy="9" r="1.9" />
  </svg>
);
export const Grip = () => (
  <svg {...base} width="16" height="16" viewBox="0 0 16 16" stroke="currentColor" strokeWidth="2.2">
    <path d="M1 4h14M1 8h14M1 12h14" />
  </svg>
);
export const Check = () => (
  <svg {...base} width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="2.8">
    <path d="M3 9.5l4 4L15 5" />
  </svg>
);
export const Close = () => (
  <svg {...base} width="18" height="18" viewBox="0 0 18 18" stroke="currentColor" strokeWidth="2.4">
    <path d="M2 2l14 14M16 2L2 16" />
  </svg>
);
export const Chevron = ({ up }: { up?: boolean }) => (
  <svg {...base} width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2.6">
    <path d={up ? "M4 13l6-6 6 6" : "M4 7l6 6 6-6"} />
  </svg>
);
export const Speaker = ({ on }: { on: boolean }) => (
  <svg {...base} width="22" height="22" viewBox="0 0 22 22" fill="none" stroke="currentColor" strokeWidth="2">
    <path d="M3 8.5v5h3.5l4.5 4v-13l-4.500 4z" fill="currentColor" />
    <path d={on ? "M14 8a4 4 0 0 1 0 6M16.5 5.500a8 8 0 0 1 0 11" : "M14.5 8.5l5 5M19.5 8.5l-5 5"} />
  </svg>
);

/** The sun when it is dark, for back to light, and the moon when it is light. */
export const DayNight = ({ dark }: { dark: boolean }) => (
  <svg {...line} width={20} height={20}>
    <path d={dark ? SKIES.sun : "M20 14.500A8.500 8.500 0 0 1 9.500 4a8.500 8.500 0 1 0 10.500 10.500z"} />
  </svg>
);

const line = { ...base, width: 22, height: 22, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinejoin: "round", strokeLinecap: "round" } as const;
const SHAPES = {
  flight: "M10.500 13.500 3 11.200V9l7.500 1V4.500a1.500 1.500 0 0 1 3 0V10l7.500-1v2.200l-7.500 2.300v4.300l2.300 1.700v1.500L12 20l-3.800 1v-1.500l2.300-1.700z",
  ride: "M6 3.500h12a1.500 1.500 0 0 1 1.500 1.500v12.500h-15V5A1.500 1.500 0 0 1 6 3.500zM4.500 11.500h15M7.500 17.500V21M16.500 17.500V21M8 14.600h.01M16 14.600h.01",
  stay: "M3 5v15M3 16h18v4M21 16v-3a3 3 0 0 0-3-3h-7v6M7 12.500h.01",
  meal: "M7 3v18M4 3v5a3 3 0 0 0 6 0V3M17 21v-7h-2.500V7.500C14.500 5 15.500 3 17 3z",
  ticket: "M3 7h18v3.500a1.500 1.500 0 0 0 0 3V17H3v-3.500a1.500 1.500 0 0 0 0-3zM14 7v2M14 11v2M14 15v2",
  other: "M6 3h12v18l-6-4-6 4z",
  food: "M7 3v18M4 3v5a3 3 0 0 0 6 0V3M17 21v-7h-2.5V7.500C14.500 5 15.500 3 17 3z",
  cafe: "M4 9h13v5a6 6 0 0 1-6 6h-1a6 6 0 0 1-6-6zM17 10h1.500a2.500 2.500 0 0 1 0 5H17M8 3v3M12.500 3v3",
  sight: "M2.500 20 9.500 8l4 6.800 2.300-3.300L21.500 20zM17.500 3.500a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
  photo: "M3 8.500A1.500 1.500 0 0 1 4.500 7H8l1.500-3h5L16 7h3.500A1.500 1.500 0 0 1 21 8.500V19H3zM12 9.500a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7z",
  museum: "M3 21h18M5 21V10M19 21V10M9.500 21V10M14.500 21V10M3 10h18L12 3z",
  market: "M3 10h18l-2 10H5zM7.500 10l3-6.500M16.500 10l-3-6.500M9 13.500v3M12 13.500v3M15 13.500v3",
  shop: "M4.500 4h15L21 9H3zM5 9v11h14V9M9.500 20v-6h5v6",
} as const;
export type Shape = keyof typeof SHAPES;
export const Icon = ({ of }: { of: Shape }) => (
  <svg {...line}>
    <path d={SHAPES[of]} />
  </svg>
);
/** The same for the signs on the map, which React does not draw. */
export const iconMarkup = (of: Shape) =>
  `<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="${SHAPES[of]}"/></svg>`;
const SKIES: Record<Sky, string> = {
  sun: "M12 7.500a4.500 4.500 0 1 0 0 9 4.500 4.500 0 0 0 0-9zM12 2v2.500M12 19.500V22M2 12h2.500M19.500 12H22M4.900 4.900l1.800 1.800M17.300 17.300l1.800 1.800M4.900 19.100l1.800-1.800M17.300 6.700l1.800-1.800",
  fair: "M8 3v1.500M2.500 9H4M4.200 5.200l1 1M11.800 5.200l-1 1M5.500 12.500A3.500 3.500 0 1 1 11 8.300M9 20h8.500a3.500 3.500 0 0 0 .4-7A5 5 0 0 0 8.500 13 3.500 3.500 0 0 0 9 20z",
  cloud: "M7 19h10.500a4 4 0 0 0 .6-8A6 6 0 0 0 6.600 10.500 4.300 4.300 0 0 0 7 19z",
  fog: "M7 14h10.500a3.600 3.600 0 0 0 .5-7A5.500 5.500 0 0 0 7.300 6.500 3.800 3.800 0 0 0 7 14zM5 18h14M8 21.500h8",
  rain: "M7 14.500h10.500a3.600 3.600 0 0 0 .5-7A5.500 5.500 0 0 0 7.300 7 3.800 3.800 0 0 0 7 14.500zM8.500 18l-1 3M12.500 18l-1 3M16.500 18l-1 3",
  storm: "M7 14.500h10.500a3.600 3.600 0 0 0 .5-7A5.500 5.500 0 0 0 7.300 7 3.800 3.800 0 0 0 7 14.500zM12.500 12l-2.500 4.500h4L11.500 21.500",
  snow: "M7 14.500h10.500a3.600 3.600 0 0 0 .5-7A5.500 5.500 0 0 0 7.300 7 3.800 3.800 0 0 0 7 14.500zM8 18.500h.01M12 18.500h.01M16 18.500h.01M10 21.500h.01M14 21.500h.01",
};
export const SkyIcon = ({ sky }: { sky: Sky }) => (
  <svg {...line} className={`sky is-${sky}`}>
    <path d={SKIES[sky]} />
  </svg>
);
export const HeartShape = () => (
  <svg {...line} width={20} height={20}>
    <path d="M12 20.5C5 15.500 3 12 3 8.700A4.700 4.700 0 0 1 12 6.500a4.700 4.700 0 0 1 9 2.200c0 3.300-2 6.800-9 11.800z" />
  </svg>
);
export const Picture = () => (
  <svg {...line} width={20} height={20}>
    <rect x="3" y="4" width="18" height="16" rx="2.5" />
    <circle cx="8.5" cy="9" r="1.5" />
    <path d="M3.5 18.5l4.5-4.5 2.5 2.5 5.5-5.5 4.5 4.5" />
  </svg>
);
