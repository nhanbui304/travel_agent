import { useEffect, useSyncExternalStore } from "react";
import { call } from "./api";
import { findCity } from "./cities";
import { currentUser, type Me } from "./supabase/session";
import type { PlaceOption } from "./trip";

/** A saved place. `city` comes without accents, the way the catalog keeps it. */
export type SavedPlace = PlaceOption & { place_id: string; city: string; loved?: number };

type State = {
  /** undefined: not known yet; null: signed out. */
  me: Me | null | undefined;
  places: SavedPlace[] | null;
  failed: boolean;
};

const START: State = { me: undefined, places: null, failed: false };
// One list for the whole page, because the same place can have a heart in several spots.
let state = START;
let asked = false;
const listeners = new Set<() => void>();

function set(next: Partial<State>) {
  state = { ...state, ...next };
  for (const tell of listeners) tell();
}

/** Lets a missing number of the server be missing here as well. */
const clean = (place: SavedPlace) =>
  Object.fromEntries(Object.entries(place).filter(([, value]) => value !== null)) as SavedPlace;

export async function loadFavourites() {
  asked = true;
  const me = await currentUser().catch(() => null);
  set({ me, failed: false });
  if (!me) return;
  const answer = await call<{ places: SavedPlace[] }>("GET", "/api/favourites");
  if (answer.ok) set({ places: answer.body.places.map(clean) });
  else set({ failed: true });
}

export function forgetFavourites() {
  state = START;
  asked = false;
}

/** Shown at once, and taken back when it could not be saved. Answers whether it was. */
export async function toggleFavourite(place: PlaceOption & { place_id: string }): Promise<boolean> {
  const { place_id } = place;
  const before = state.places ?? [];
  const was = before.find((other) => other.place_id === place_id);
  const url = `/api/favourites/${encodeURIComponent(place_id)}`;
  if (was) {
    set({ places: before.filter((other) => other !== was) });
    const answer = await call("DELETE", url);
    if (!answer.ok) set({ places: [was, ...(state.places ?? [])] });
    return answer.ok;
  }
  const others = () => (state.places ?? []).filter((other) => other.place_id !== place_id);
  set({ places: [{ city: "", ...place }, ...before] });
  const answer = await call<SavedPlace>("PUT", url);
  // The answer knows the city.
  set({ places: answer.ok ? [clean(answer.body), ...others()] : others() });
  return answer.ok;
}

const subscribe = (tell: () => void) => {
  listeners.add(tell);
  return () => listeners.delete(tell);
};

export function useFavourites() {
  const now = useSyncExternalStore(subscribe, () => state, () => START);
  useEffect(() => {
    if (!asked) loadFavourites();
  }, []);
  return now;
}

/** "da lat" as people write it. */
export const cityName = (city: string) =>
  findCity(city)?.name ?? city.replace(/(^|\s)\S/g, (letter) => letter.toUpperCase());

export const sameCity = (a: string, b: string) => cityName(a) === cityName(b);

/** Cities in the order of their newest saved place. */
export function byCity(places: SavedPlace[]): [string, SavedPlace[]][] {
  const groups = new Map<string, SavedPlace[]>();
  for (const place of places) {
    // Just saved, the server has not said yet where it is.
    const name = place.city ? cityName(place.city) : "Vừa lưu";
    groups.set(name, [...(groups.get(name) ?? []), place]);
  }
  return [...groups];
}

export async function readLoved(city: string): Promise<SavedPlace[]> {
  const answer = await call<{ places: SavedPlace[] }>("GET", `/api/loved?${new URLSearchParams({ city })}`);
  return answer.ok && Array.isArray(answer.body.places) ? answer.body.places.map(clean) : [];
}
