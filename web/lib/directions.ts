import type { Activity } from "./trip";

/** Up to here one walks to the next stop. Kept the same as WALK_KM in services/transit.py. */
export const WALK_KM = 1.2;

const MODES: Record<string, string> = { transit: "transit", motorbike: "two-wheeler" };

type Place = Pick<Activity, "lat" | "lon">;

/** Google Maps with the way from one stop to the next. `onTheWay`: from where the phone is, so that it can guide right away. */
export function legUrl(from: Place, to: Place, transport: string | undefined, km: number, onTheWay = false): string | undefined {
  if (from.lat === undefined || from.lon === undefined || to.lat === undefined || to.lon === undefined) return undefined;
  const walks = transport === "walk" || (transport === "transit" && km <= WALK_KM);
  const params = new URLSearchParams({
    api: "1",
    ...(!onTheWay && { origin: `${from.lat},${from.lon}` }),
    destination: `${to.lat},${to.lon}`,
    travelmode: walks ? "walking" : (transport && MODES[transport]) || "driving",
  });
  return `https://www.google.com/maps/dir/?${params}`;
}
