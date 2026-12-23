import { expect, it } from "vitest";
import { airportNear, AIRPORTS, middleOf } from "./airports";
import { parseTrip } from "./trip";
import { flightDrafts, flightPages, formatMinutes, formatPhone, kmToStops, openStayDraft, sortStays, stayDates, stayDraft, stayLink, stayPages, type FlightFound, type StayFound } from "./travelSearch";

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

it("keeps a stay from open data with its address and phone, and no price", () => {
  const dates = { check_in: "2027-01-05", check_out: "2027-01-07" };
  const found = { name: "Nhà Lá", kind: "homestay" as const, lat: 1, lon: 2, address: "2 Yersin", phone: "+84912345678" };
  expect(openStayDraft(found, dates)).toEqual({
    kind: "stay", title: "Nhà Lá", address: "2 Yersin", lat: 1, lon: 2, start_date: "2027-01-05", end_date: "2027-01-07",
    note: "Điện thoại: 0912 345 678", pending: true,
  });
  expect(openStayDraft({ ...found, address: "", phone: "" }, dates)).toEqual({
    kind: "stay", title: "Nhà Lá", lat: 1, lon: 2, start_date: "2027-01-05", end_date: "2027-01-07", pending: true,
  });
  expect(["+842633822222", "+842439845986"].map(formatPhone)).toEqual(["0263 3822 222", "024 3984 5986"]);
});

it("opens the pages for rooms at the place and the dates", () => {
  const query = { check_in: "2027-01-20", check_out: "2027-01-22", people: 4, area: "" };
  const open = (destination: string, more = {}) => {
    const { booking, airbnb, google } = stayPages(destination, { ...query, ...more });
    return { booking: new URL(booking).searchParams, airbnb: new URL(airbnb), google: new URL(google).searchParams.get("q") };
  };
  const { booking, airbnb, google } = open("Phú Yên");
  expect(Object.fromEntries(booking)).toMatchObject({ ss: "Phú Yên", checkin: "2027-01-20", checkout: "2027-01-22", group_adults: "4" });
  expect(decodeURIComponent(airbnb.pathname)).toBe("/s/Phú Yên/homes");
  expect(Object.fromEntries(airbnb.searchParams)).toEqual({ checkin: "2027-01-20", checkout: "2027-01-22", adults: "4" });
  // In another language Google takes other dates.
  expect(google).toBe("hotels in Phú Yên from January 20 2027 to January 22 2027");

  // Booking takes "TP HCM" for a university there, and finds nothing with a part of the city.
  const market = open("TP HCM", { area: "chợ Bến Thành" });
  expect(market.booking.get("ss")).toBe("TP. Hồ Chí Minh");
  expect(decodeURIComponent(market.airbnb.pathname)).toBe("/s/chợ Bến Thành, TP HCM/homes");
  expect(market.google).toBe("hotels in chợ Bến Thành TP HCM from January 20 2027 to January 22 2027");

  const undated = open("Huế", { check_in: "", check_out: "" });
  expect([undated.booking.has("checkin"), undated.airbnb.searchParams.has("checkin"), undated.google]).toEqual([false, false, "hotels in Huế"]);
});

it("opens the pages for flights there and back, or one way", () => {
  const query = { departure: "SGN", arrival: "TBB", leave: "2027-01-20", back: "2027-01-23", people: 2 };
  const both = flightPages(query)!;
  // Other words, such as how many people, leave the page empty or change the dates.
  expect(new URL(both.google).searchParams.get("q")).toBe("Flights to TBB from SGN on 2027-01-20 through 2027-01-23");
  expect(both.traveloka).toBe("https://www.traveloka.com/vi-vn/flight/fulltwosearch?ap=SGN.TBB&dt=20-1-2027.23-1-2027&ps=2.0.0&sc=ECONOMY");
  const there = flightPages({ ...query, back: null })!;
  expect(new URL(there.google).searchParams.get("q")).toBe("Flights to TBB from SGN on 2027-01-20 oneway");
  expect(there.traveloka).toBe("https://www.traveloka.com/vi-vn/flight/fullsearch?ap=SGN.TBB&dt=20-1-2027.NA&ps=2.0.0&sc=ECONOMY");
  for (const missing of [{ arrival: "" }, { leave: "" }, { back: "" }, { arrival: "SGN" }]) expect(flightPages({ ...query, ...missing })).toBeNull();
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
