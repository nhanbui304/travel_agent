import data from "./demoTrip.json";
import type { TripData } from "./trip";

/** The sample trip. It has no `access`, so it is never saved on the server. */
export const demoTrip = data as unknown as TripData;
