import { expect, it } from "vitest";
import { airportNear, AIRPORTS, middleOf } from "./airports";
import { parseTrip } from "./trip";
import { flightDrafts, formatMinutes, kmToStops, sortStays, stayDates, stayDraft, stayLink, type FlightFound, type StayFound } from "./travelSearch";

const trip = (destination: string, ...days: object[][]) =>
  parseTrip({
    id: "t",
    request: { destination, start_date: "2027-01-05" },
    itinerary: { days: days.map((activities, i) => ({ day_number: i + 1, activities })) },
  });

it("lands at the airport closest to the trip", () => {
  const near = (city: string) => airportNear(trip(city, []))?.code;
  expect(["Vũng Tàu", "Sa Pa", "Hội An", "Đà Lạt", "Hạ Long", "Singapore", "Kyoto"].map(near)).toEqual([
    "SGN", "HAN", "DAD", "DLI", "HPH", "SIN", "KIX",
  ]);
  expect(near("Chỗ lạ")).toBeUndefined();
  expect(airportNear(trip("Chỗ lạ", [{ title: "x", lat: 16.05, lon: 108.2 }]))?.code).toBe("DAD");
  expect(new Set(AIRPORTS.map(({ code }) => code)).size).toBe(AIRPORTS.length);
});

const stay = (name: string, extra: Partial<StayFound> = {}): StayFound => ({ name, currency: "VND", amenities: [], ...extra });

it("sorts stays by what matters", () => {
  const plan = trip("Singapore", [{ title: "a", lat: 1.3, lon: 103.8 }, { title: "b", lat: 1.3, lon: 103.82 }, { title: "c" }]);
  const stays = [
    stay("xa", { lat: 1.4, lon: 103.81, total: 100, rating: 4.7, reviews: 1000 }),
    stay("giữa", { lat: 1.3, lon: 103.81, total: 300, rating: 4.9, reviews: 5 }),
    stay("không rõ"),
  ];
  const names = (order: "near" | "price" | "rating") => sortStays(plan, stays, order).map(({ name }) => name);
  expect(names("near")).toEqual(["giữa", "xa", "không rõ"]);
  expect(names("price")).toEqual(["xa", "giữa", "không rõ"]);
  expect(names("rating")).toEqual(["xa", "giữa", "không rõ"]);
  expect(kmToStops(plan, stays[1])).toBeCloseTo(1.11, 1);
  expect(kmToStops(plan, stays[2])).toBeUndefined();
});

it("stays from the first day to the last, one night at least", () => {
  expect(stayDates(trip("Huế", [], [], []))).toEqual({ check_in: "2027-01-05", check_out: "2027-01-07" });
  expect(stayDates(trip("Huế", []))).toEqual({ check_in: "2027-01-05", check_out: "2027-01-06" });
});

it("turns what was found into bookings that are not booked yet", () => {
  const dates = { check_in: "2027-01-05", check_out: "2027-01-07" };
  expect(stayDraft(stay("Gracery", { total: 3_000_000, check_in_time: "15:00", link: "https://x.com/a", lat: 1, lon: 2 }), dates)).toEqual({
    kind: "stay", title: "Gracery", lat: 1, lon: 2, start_date: "2027-01-05", start_time: "15:00", end_date: "2027-01-07",
    amount: 3_000_000, currency: "VND", link: "https://x.com/a", pending: true,
  });
  expect(stayDraft(stay("Nhà", { link: "javascript:alert(1)" }), dates)).toEqual({
    kind: "stay", title: "Nhà", start_date: "2027-01-05", end_date: "2027-01-07", pending: true,
  });

  const flight = (number: string, extra: Partial<FlightFound> = {}): FlightFound => ({
    numbers: [number], airlines: ["Vietnam Airlines"], from_place: "SGN", to_place: "SIN", start_date: "2027-01-05",
    start_time: "09:20", end_date: "2027-01-05", end_time: "12:25", via: [], currency: "VND", ...extra,
  });
  const there = flight("VN 655", { price: 5_000_000 });
  expect(flightDrafts(there)).toEqual([
    {
      kind: "flight", title: "VN 655 Vietnam Airlines", from_place: "SGN", to_place: "SIN", start_date: "2027-01-05",
      start_time: "09:20", end_time: "12:25", amount: 5_000_000, currency: "VND", pending: true,
    },
  ]);
  const both = flightDrafts(there, flight("VN 654", { price: 5_200_000, end_date: "2027-01-06" }));
  expect(both.map(({ amount, end_date, note }) => [amount, end_date, note])).toEqual([
    [5_200_000, undefined, "Giá khứ hồi."],
    [0, "2027-01-06", "Giá đã tính ở chuyến đi."],
  ]);
});

it("writes how long a flight takes", () => {
  expect([125, 60, 45].map(formatMinutes)).toEqual(["2 giờ 5 phút", "1 giờ", "45 phút"]);
});

it("opens the page of a hotel that is still on http, and nothing that is not a page", () => {
  const link = (url?: string) => stayLink(stay("a", { link: url }));
  expect([link("http://www.snooze-inn.com/"), link("https://a.com/x")]).toEqual(["http://www.snooze-inn.com/", "https://a.com/x"]);
  expect([link("javascript:alert(1)"), link("http://a b"), link()]).toEqual([undefined, undefined, undefined]);
});

it("knows where a trip without stops is", () => {
  const empty = (destination: string, options: object[] = []) =>
    parseTrip({ id: "t", request: { destination }, itinerary: { days: [{ day_number: 1, activities: [] }], options } });
  const around = [{ name: "A", lat: 15, lon: 108 }, { name: "B", lat: 15.2, lon: 108.2 }, { name: "C", lat: 21, lon: 105 }, { name: "D" }];
  expect(middleOf(empty("Phú Yên"))).toMatchObject({ lat: 13.09, lon: 109.3 });
  expect(middleOf(empty("Làng chưa ai biết", around))).toEqual({ lat: 15.2, lon: 108 });
  expect(middleOf(empty("Làng chưa ai biết"))).toBeUndefined();
});
