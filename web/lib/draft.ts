import { parseTrip, type TripData } from "./trip";

// Until trips can be saved to an account, edits live in this browser.
const keyOf = (id: string) => `trip-draft:${id}`;

export function readDraft(id: string): TripData | null {
  try {
    const text = localStorage.getItem(keyOf(id));
    if (!text) return null;
    const data = JSON.parse(text) as TripData;
    parseTrip(data);
    return data;
  } catch {
    return null;
  }
}

/** False when the browser refuses to store it, for example in some private windows. */
export function saveDraft(data: TripData): boolean {
  try {
    localStorage.setItem(keyOf(data.id), JSON.stringify(data));
    return true;
  } catch {
    return false;
  }
}

export function clearDraft(id: string): void {
  try {
    localStorage.removeItem(keyOf(id));
  } catch {
    // Nothing was stored then either.
  }
}
