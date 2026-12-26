import { useSyncExternalStore } from "react";

// Size and lettering of the text. They stand on <html>, where globals.css reads them; without one it is the first way.
export const SIZES = { normal: "Vừa", small: "Nhỏ", large: "Lớn", huge: "Rất lớn" } as const;
export const FONTS = { sign: "Biển báo", modern: "Hiện đại", round: "Tròn trịa", serif: "Có chân" } as const;
export const THEMES = { auto: "Theo máy", light: "Sáng", dark: "Tối" } as const;
type Look = { size: keyof typeof SIZES; font: keyof typeof FONTS; theme: keyof typeof THEMES };

const USUAL: Look = { size: "normal", font: "sign", theme: "auto" };
const listeners = new Set<() => void>();

const wantsDark = () => window.matchMedia?.("(prefers-color-scheme: dark)");
export const isDark = () => "dark" in document.documentElement.dataset;

/** Puts data-dark on <html>, where globals.css reads it, from the choice or else from the device. */
function shade(): void {
  const { theme } = document.documentElement.dataset;
  document.documentElement.toggleAttribute("data-dark", theme ? theme === "dark" : (wantsDark()?.matches ?? false));
}
if (typeof window !== "undefined") {
  // The device turns dark in the evening while the page is open.
  wantsDark()?.addEventListener?.("change", () => {
    shade();
    listeners.forEach((listener) => listener());
  });
}

export function setLook<K extends keyof Look>(what: K, value: Look[K]): void {
  const usual = value === USUAL[what];
  if (usual) delete document.documentElement.dataset[what];
  else document.documentElement.dataset[what] = value;
  try {
    if (usual) localStorage.removeItem(what);
    else localStorage.setItem(what, value);
  } catch {
    // It still holds until the page is closed.
  }
  if (what === "theme") shade();
  listeners.forEach((listener) => listener());
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};
export const useLook = (what: keyof Look): string =>
  useSyncExternalStore(subscribe, () => document.documentElement.dataset[what] ?? USUAL[what], () => USUAL[what]);
export const useDark = (): boolean => useSyncExternalStore(subscribe, isDark, () => false);
