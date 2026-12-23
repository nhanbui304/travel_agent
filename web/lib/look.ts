import { useSyncExternalStore } from "react";

// Size and lettering of the text. They stand on <html>, where globals.css reads them; without one it is the first way.
export const SIZES = { normal: "Vừa", small: "Nhỏ", large: "Lớn", huge: "Rất lớn" } as const;
export const FONTS = { sign: "Biển báo", modern: "Hiện đại", round: "Tròn trịa", serif: "Có chân" } as const;
type Look = { size: keyof typeof SIZES; font: keyof typeof FONTS };

const USUAL: Look = { size: "normal", font: "sign" };
const listeners = new Set<() => void>();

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
  listeners.forEach((listener) => listener());
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};
export const useLook = (what: keyof Look): string =>
  useSyncExternalStore(subscribe, () => document.documentElement.dataset[what] ?? USUAL[what], () => USUAL[what]);
