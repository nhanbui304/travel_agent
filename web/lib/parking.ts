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

export type ParkingInfo = { car_parks: CarPark[]; answer: ParkingAnswer | null; can_ask: boolean };

// Kept for as long as the page is open.
const known = new Map<string, ParkingInfo>();

export const knownParking = (id: string) => known.get(id);

const path = (id: string) => `/api/places/${encodeURIComponent(id)}/parking`;

/** Only what is already known, which costs nothing. */
export async function loadParking(id: string): Promise<ParkingInfo> {
  const response = await fetch(path(id), { headers: keyHeaders() });
  if (!response.ok) throw new Error("parking");
  const info = (await response.json()) as ParkingInfo;
  known.set(id, info);
  return info;
}

export async function askParking(id: string, info: ParkingInfo): Promise<ParkingInfo> {
  const response = await fetch(path(id), { method: "POST", headers: { ...(await authHeaders()), ...keyHeaders() } });
  if (!response.ok) throw new Error("parking");
  const next = { ...info, answer: (await response.json()).answer, can_ask: false };
  known.set(id, next);
  return next;
}
