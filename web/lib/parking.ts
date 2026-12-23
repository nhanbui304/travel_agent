import { keyHeaders } from "./ownKeys";
import { authHeaders } from "./supabase/session";

export type CarPark = {
  name: string;
  lat: number;
  lon: number;
  metres: number;
  minutes: number;
  covered: boolean;
  fee: boolean | null;
};

export type ParkingAnswer = {
  level: "yes" | "maybe" | "hard" | "unknown";
  google_lot: boolean;
  google_link: string;
  remarks: { source: "google" | "reviews" | "web"; quote: string; by: string; when: string; url: string }[];
};

export type ParkingInfo = { car_parks: CarPark[]; answer: ParkingAnswer | null; can_ask: boolean; at: { lat: number; lon: number } | null };

/** A saved place by its id, any other by its name and position. */
export type ParkingPlace = { place_id?: string; name: string; city: string; lat?: number; lon?: number };

// Kept for as long as the page is open.
const known = new Map<string, ParkingInfo>();

/** Null when there is too little to go by. */
export function parkingPath({ place_id, name, city, lat, lon }: ParkingPlace): string | null {
  if (place_id) return `/api/places/${encodeURIComponent(place_id)}/parking`;
  if (!name || !city || lat === undefined || lon === undefined) return null;
  return `/api/parking?${new URLSearchParams({ name, city, lat: String(lat), lon: String(lon) })}`;
}

export const knownParking = (path: string) => known.get(path);

/** Only what is already known, which costs nothing. */
export async function loadParking(path: string): Promise<ParkingInfo> {
  const response = await fetch(path, { headers: keyHeaders() });
  if (!response.ok) throw new Error("parking");
  const info = (await response.json()) as ParkingInfo;
  known.set(path, info);
  return info;
}

export async function askParking(path: string, info: ParkingInfo): Promise<ParkingInfo> {
  const response = await fetch(path, { method: "POST", headers: { ...(await authHeaders()), ...keyHeaders() } });
  if (!response.ok) throw new Error("parking");
  const next = { ...info, answer: (await response.json()).answer, can_ask: false };
  known.set(path, next);
  return next;
}
