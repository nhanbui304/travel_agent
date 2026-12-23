import { keyHeaders } from "./ownKeys";
import { authHeaders } from "./supabase/session";
import { parseTrip, type TripData } from "./trip";

export type TripResult = { status: "ok"; data: TripData } | { status: "missing" } | { status: "forbidden" } | { status: "error" };

/** `status` is 0 when the server could not be reached. */
export type Answer<T> = { ok: true; body: T } | { ok: false; status: number; message: string };

/** A signed-in request. Problems come back as a message that can be shown. */
export async function call<T>(
  method: "GET" | "POST" | "PUT" | "DELETE",
  url: string,
  body?: object,
  headers?: Record<string, string>,
): Promise<Answer<T>> {
  let status = 0;
  const form = body instanceof FormData;
  try {
    const response = await fetch(url, {
      method,
      // The browser itself sets the type of a form, because it holds the separator between parts.
      headers: { ...(await authHeaders()), ...(body && !form && { "Content-Type": "application/json" }), ...headers },
      body: form ? body : body && JSON.stringify(body),
      cache: "no-store",
    });
    status = response.status;
    const answer = await response.json();
    if (response.ok) return { ok: true, body: answer };
    return { ok: false, status, message: typeof answer?.detail === "string" ? answer.detail : FAILED };
  } catch {
    return { ok: false, status, message: FAILED };
  }
}

const FAILED = "Chưa làm được, thử lại nhé.";

export async function loadTrip(id: string): Promise<TripResult> {
  try {
    const response = await fetch(`/api/trips/${encodeURIComponent(id)}`, {
      cache: "no-store",
      headers: await authHeaders(),
    });
    if (response.status === 404) return { status: "missing" };
    if (response.status === 403) return { status: "forbidden" };
    if (!response.ok) return { status: "error" };
    const data = (await response.json()) as TripData;
    parseTrip(data);
    return { status: "ok", data };
  } catch {
    return { status: "error" };
  }
}

export type PlaceSummary = {
  /** Empty for a place from open data, which has a position instead. */
  place_id: string;
  name: string;
  category: string;
  address: string;
  rating: number | null;
  reviews: number | null;
  thumbnail: string | null;
  hours: string;
  lat?: number;
  lon?: number;
};

export type PlaceDetails = {
  description: string;
  description_auto: boolean;
  address: string;
  hours: string;
  photos: string[];
  reviews: { author_first_name: string; rating: number | null; text: string; relative_date: string }[];
  menu_highlights: { title: string; price: string }[];
  menu_url: string | null;
};

export type PlaceInfo = { place: PlaceSummary; details: PlaceDetails | null; can_load: boolean };

// Kept for as long as the page is open.
const known = new Map<string, PlaceInfo>();

export const knownPlace = (id: string) => known.get(id);
export const forgetPlaces = () => known.clear();

/** Null when nothing is known about the place. Throws when it could not be checked. */
export async function loadPlace(id: string): Promise<PlaceInfo | null> {
  const response = await fetch(`/api/places/${encodeURIComponent(id)}`, { headers: keyHeaders() });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error("place");
  const info = (await response.json()) as PlaceInfo;
  known.set(id, info);
  return info;
}

export async function loadPlaceDetails(info: PlaceInfo): Promise<PlaceInfo> {
  const id = info.place.place_id;
  const response = await fetch(`/api/places/${encodeURIComponent(id)}/details`, {
    method: "POST",
    headers: { ...(await authHeaders()), ...keyHeaders() },
  });
  if (!response.ok) throw new Error("details");
  const next = { ...info, details: (await response.json()).details, can_load: false };
  known.set(id, next);
  return next;
}

export async function searchPlaces(city: string, q: string, signal: AbortSignal): Promise<PlaceSummary[]> {
  const response = await fetch(`/api/places?${new URLSearchParams({ city, q })}`, { signal });
  if (!response.ok) throw new Error("search");
  return (await response.json()).places;
}
