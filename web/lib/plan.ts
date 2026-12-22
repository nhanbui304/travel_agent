import { call, type Answer } from "./api";
import type { TripData } from "./trip";

/** A shorter way round one day, to look at before applying it. */
export type Arrangement = {
  order: string[];
  saved_minutes: number;
  total_minutes: number;
  /** Worked out from distances, because real routes could not be loaded. */
  estimated: boolean;
  stops: { id: string; title: string; start_time: string | null }[];
};

export const arrangeDay = (
  { request, itinerary }: TripData,
  day: number,
): Promise<Answer<{ arrangement: Arrangement | null }>> => call("POST", "/api/plan/arrange", { request, itinerary, day });

/** "vung-tau" from "Vũng Tàu". */
export const fileName = (text: string) =>
  text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/gi, "d")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "") || "chuyen-di";

/** Saves the trip as a calendar file. False when it could not be made. */
export async function downloadCalendar({ request, itinerary }: TripData): Promise<boolean> {
  try {
    const response = await fetch("/api/plan/ics", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ request, itinerary }),
    });
    if (!response.ok) return false;
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = `${fileName(request.destination ?? "")}.ics`;
    link.click();
    // Some browsers start reading the file only after the click has finished.
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
    return true;
  } catch {
    return false;
  }
}
