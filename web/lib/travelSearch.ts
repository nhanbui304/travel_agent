import { call, type Answer } from "./api";
import { middleOf, km } from "./airports";
import { findCity } from "./cities";
import { dateOfDay, type Draft } from "./extras";
import { keyHeaders } from "./ownKeys";
import type { Trip } from "./trip";

export type StayFound = {
  name: string;
  lat?: number;
  lon?: number;
  rating?: number;
  reviews?: number;
  stars?: number;
  per_night?: number;
  total?: number;
  currency: string;
  check_in_time?: string;
  check_out_time?: string;
  thumbnail?: string;
  link?: string;
  amenities: string[];
  address?: string;
};
export const STAY_KINDS = {
  hotel: "Khách sạn",
  homestay: "Homestay",
  resort: "Resort",
  villa: "Villa",
  guesthouse: "Nhà nghỉ",
  hostel: "Hostel",
  apartment: "Căn hộ",
  camping: "Cắm trại",
};
export type StayKind = keyof typeof STAY_KINDS;
/** From open data: where it is and what it is called, without prices, photos or ratings. */
export type OpenStay = { name: string; kind: StayKind; lat: number; lon: number; address: string; phone: string };
export type FlightFound = {
  numbers: string[];
  airlines: string[];
  from_place: string;
  to_place: string;
  start_date: string;
  start_time: string;
  end_date: string;
  end_time: string;
  minutes?: number;
  via: string[];
  price?: number;
  currency: string;
  logo?: string;
  token?: string;
};
export type StayQuery = { check_in: string; check_out: string; people: number; area: string };
export type FlightQuery = { departure: string; arrival: string; leave: string; back: string | null; people: number };

// Each search costs the site something, so what was found stays for as long as the page is open.
const found = new Map<string, object>();
export const forgetSearches = () => found.clear();

async function look<T extends object>(url: string, body: object): Promise<Answer<T>> {
  const key = JSON.stringify([url, body]);
  const known = found.get(key);
  if (known) return { ok: true, body: known as T };
  const answer = await call<T>("POST", url, body, keyHeaders());
  if (answer.ok) found.set(key, answer.body);
  return answer;
}

const path = (trip: string, what: string) => `/api/trips/${encodeURIComponent(trip)}/${what}`;
export const findStays = (trip: string, query: StayQuery) => look<{ stays: StayFound[] }>(path(trip, "stays"), query);
/** The nearest to the stops first. Costs nothing, so it is asked again whenever the stops may have changed. */
export const openStays = (trip: string) => call<{ stays: OpenStay[] }>("GET", path(trip, "open-stays"));
/** With the token of a flight there, the flights back that go with it. */
export const findFlights = (trip: string, query: FlightQuery, token = "") =>
  look<{ flights: FlightFound[] }>(path(trip, "flights"), { ...query, token });

/** How far a stay is from the stops of the trip, on average, in a straight line. */
export function kmToStops(trip: Trip, stay: { lat?: number; lon?: number }): number | undefined {
  if (stay.lat === undefined || stay.lon === undefined) return undefined;
  const from = { lat: stay.lat, lon: stay.lon };
  const stops = trip.days
    .flatMap((day) => day.activities)
    .flatMap(({ lat, lon }) => (lat !== undefined && lon !== undefined ? [{ lat, lon }] : []));
  if (!stops.length) {
    const middle = middleOf(trip);
    return middle && km(from, middle);
  }
  return stops.reduce((sum, stop) => sum + km(from, stop), 0) / stops.length;
}

export type StayOrder = "near" | "price" | "rating";

export function sortStays(trip: Trip, stays: StayFound[], order: StayOrder): StayFound[] {
  // Fifty people saying 4,9 is less sure than a thousand saying 4,7.
  const trust = ({ rating = 0, reviews = 0 }: StayFound) => (rating * reviews + 3.8 * 100) / (reviews + 100);
  const worth = {
    near: (stay: StayFound) => kmToStops(trip, stay) ?? Infinity,
    price: (stay: StayFound) => stay.total ?? stay.per_night ?? Infinity,
    rating: (stay: StayFound) => -trust(stay),
  }[order];
  return [...stays].sort((a, b) => worth(a) - worth(b));
}

/** Nights at the trip's place: from its first day to its last. */
export function stayDates(trip: Trip): { check_in: string; check_out: string } {
  const last = Math.max(2, trip.days.length);
  return { check_in: dateOfDay(trip, 1) ?? "", check_out: dateOfDay(trip, last) ?? "" };
}

const defined = <T extends object>(fields: T): T =>
  Object.fromEntries(Object.entries(fields).filter(([, value]) => value !== undefined && value !== "")) as T;

/** The page of the hotel. Many small ones are still on http, and Google gives them as they are. */
export const stayLink = ({ link = "" }: StayFound) => (/^https?:\/\/\S{1,980}$/.test(link) ? link : undefined);

export const stayDraft = (stay: StayFound, { check_in, check_out }: Pick<StayQuery, "check_in" | "check_out">): Draft =>
  defined({
    kind: "stay",
    title: stay.name.slice(0, 200),
    address: stay.address?.slice(0, 200),
    lat: stay.lat,
    lon: stay.lon,
    start_date: check_in,
    start_time: stay.check_in_time,
    end_date: check_out,
    end_time: stay.check_out_time,
    amount: stay.total,
    currency: stay.total === undefined ? undefined : stay.currency,
    link: stayLink(stay),
    pending: true,
  });

/** "+842633822222" as it is written here: "0263 3822 222". */
export const formatPhone = (phone: string) => phone.replace(/^\+84/, "0").replace(/^(02[48]|\d{4})(\d{3,4})(\d{3,4})$/, "$1 $2 $3");

export const openStayDraft = ({ phone, ...stay }: OpenStay, dates: Pick<StayQuery, "check_in" | "check_out">): Draft =>
  defined({ ...stayDraft({ ...stay, currency: "VND", amenities: [] }, dates), note: phone && `Điện thoại: ${formatPhone(phone)}` });

/** One booking for each way. The price is for both, so the way back says where it went. */
export function flightDrafts(there: FlightFound, back?: FlightFound): Draft[] {
  const draft = (flight: FlightFound, more: Partial<Draft>): Draft =>
    defined({
      kind: "flight",
      title: [flight.numbers.join(", "), flight.airlines.join(", ")].filter(Boolean).join(" ").slice(0, 200) || "Chuyến bay",
      from_place: flight.from_place,
      to_place: flight.to_place,
      start_date: flight.start_date,
      start_time: flight.start_time,
      end_date: flight.end_date === flight.start_date ? undefined : flight.end_date,
      end_time: flight.end_time,
      pending: true,
      ...more,
    });
  const price = (back ?? there).price;
  const paid = price === undefined ? {} : { amount: price, currency: there.currency };
  if (!back) return [draft(there, paid)];
  return [
    draft(there, price === undefined ? {} : { ...paid, note: "Giá khứ hồi." }),
    draft(back, price === undefined ? {} : { amount: 0, currency: there.currency, note: "Giá đã tính ở chuyến đi." }),
  ];
}

const inWords = (day: string) => {
  const date = new Date(day);
  return `${date.toLocaleDateString("en-US", { month: "long", timeZone: "UTC" })} ${date.getUTCDate()} ${date.getUTCFullYear()}`;
};

/**
 * Pages of others with the place and dates filled in, tried in December 2026. Booking knows no part of a city, and
 * Google Hotels takes the dates only in English words, without the number of people.
 */
export function stayPages(destination: string, { area, check_in, check_out, people }: StayQuery) {
  const dated = Boolean(check_in && check_out);
  const dates: Record<string, string> = dated ? { checkin: check_in, checkout: check_out } : {};
  // "TP HCM" is a university there, and "Thành phố Hồ Chí Minh" a museum.
  const city = findCity(destination)?.name === "TP HCM" ? "TP. Hồ Chí Minh" : destination;
  const words = ["hotels in", area, destination, dated && `from ${inWords(check_in)} to ${inWords(check_out)}`];
  return {
    booking: `https://www.booking.com/searchresults.vi.html?${new URLSearchParams({
      ss: city,
      ...dates,
      group_adults: String(people),
      no_rooms: "1",
      selected_currency: "VND",
    })}`,
    airbnb: `https://www.airbnb.com.vn/s/${encodeURIComponent([area, destination].filter(Boolean).join(", "))}/homes?${new URLSearchParams({
      ...dates,
      adults: String(people),
    })}`,
    google: `https://www.google.com/travel/search?${new URLSearchParams({ q: words.filter(Boolean).join(" "), hl: "vi", gl: "vn", curr: "VND" })}`,
  };
}

/** The same for flights, or null when something is missing. Google shows an empty form when the words are any different. */
export function flightPages({ departure, arrival, leave, back, people }: FlightQuery) {
  if (!departure || !arrival || departure === arrival || !leave || back === "") return null;
  const day = (date: string) => date.split("-").reverse().map(Number).join("-");
  const words = `Flights to ${arrival} from ${departure} on ${leave} ${back ? `through ${back}` : "oneway"}`;
  return {
    google: `https://www.google.com/travel/flights?${new URLSearchParams({ q: words, hl: "vi", gl: "vn", curr: "VND" })}`,
    traveloka: `https://www.traveloka.com/vi-vn/flight/${back ? "fulltwosearch" : "fullsearch"}?${new URLSearchParams({
      ap: `${departure}.${arrival}`,
      dt: `${day(leave)}.${back ? day(back) : "NA"}`,
      ps: `${people}.0.0`,
      sc: "ECONOMY",
    })}`,
  };
}

/** "2 giờ 5 phút" */
export const formatMinutes = (minutes: number) =>
  [minutes >= 60 && `${Math.floor(minutes / 60)} giờ`, minutes % 60 > 0 && `${minutes % 60} phút`].filter(Boolean).join(" ");
