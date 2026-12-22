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
export const Speaker = ({ on }: { on: boolean }) => (
  <svg {...base} width="22" height="22" viewBox="0 0 22 22" fill="none" stroke="currentColor" strokeWidth="2">
    <path d="M3 8.5v5h3.5l4.5 4v-13l-4.500 4z" fill="currentColor" />
    <path d={on ? "M14 8a4 4 0 0 1 0 6M16.5 5.500a8 8 0 0 1 0 11" : "M14.5 8.5l5 5M19.5 8.5l-5 5"} />
  </svg>
);
