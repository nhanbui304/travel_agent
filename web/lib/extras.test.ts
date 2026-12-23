import { expect, it } from "vitest";
import { abroad, dayOfDate, groupBookings, placeBookings, roughly, shortTotal, times, tripCost, type Extra } from "./extras";
import { parseTrip, type Trip } from "./trip";

const stop = (id: string, start_time?: string, extra = {}) => ({ id, title: `Điểm ${id}`, start_time, ...extra });
const trip = (days: object[][], request = {}): Trip =>
  parseTrip({
    id: "t",
    request: { destination: "Singapore", start_date: "2027-01-05", currency: "SGD", rate: 20_000, ...request },
    itinerary: { days: days.map((activities, i) => ({ day_number: i + 1, activities })) },
  });
let next = 0;
const item = (kind: Extra["kind"], extra: Partial<Extra> = {}): Extra => ({ id: `x${++next}`, kind, title: kind, ...extra });
const three = trip([[stop("a", "09:00"), stop("b", "12:00")], [stop("c", "10:00")], []]);
const lines = (all: { text: string; time?: string }[] = []) => all.map(({ time, text }) => [time, text].filter(Boolean).join(" "));

it("knows which day of the trip a date is", () => {
  expect(dayOfDate(three, "2027-01-05")).toBe(1);
  expect(dayOfDate(three, "2027-01-07")).toBe(3);
  expect(dayOfDate(three, "2027-01-04")).toBeUndefined();
  expect(dayOfDate(three, "2027-01-08")).toBeUndefined();
  expect(dayOfDate(three, undefined)).toBeUndefined();
});

it("groups bookings by date, with the undated ones last", () => {
  const groups = groupBookings(three, [
    item("other", { title: "Sim" }),
    item("meal", { title: "Tối", start_date: "2027-01-06", start_time: "19:00" }),
    item("ticket", { title: "Sáng", start_date: "2027-01-06", start_time: "08:00" }),
    item("flight", { title: "VN655", start_date: "2027-01-04" }),
    item("expense"),
    item("packing"),
  ], "day");
  expect(groups.map(({ title, note, items }) => [title, note, items.map((i) => i.title)])).toEqual([
    ["Thứ Hai, 4/1", "Ngoài ngày của chuyến", ["VN655"]],
    ["Ngày 2, Thứ Tư, 6/1", undefined, ["Sáng", "Tối"]],
    ["Chưa có ngày", undefined, ["Sim"]],
  ]);
});

it("groups bookings by kind, in the order of a trip and then by date", () => {
  const groups = groupBookings(three, [
    item("ticket", { title: "Vịnh" }),
    item("flight", { title: "Về", start_date: "2027-01-07" }),
    item("flight", { title: "Đi", start_date: "2027-01-05" }),
    item("expense"),
  ], "kind");
  expect(groups.map(({ title, kind, items }) => [title, kind, items.map((i) => i.title)])).toEqual([
    ["Máy bay", "flight", ["Đi", "Về"]],
    ["Vé tham quan", "ticket", ["Vịnh"]],
  ]);
});

it("shows a stay on every day it covers", () => {
  const stay = item("stay", { title: "Gracery", start_date: "2027-01-05", start_time: "15:00", end_date: "2027-01-07", end_time: "11:00" });
  const { days } = placeBookings(three, [stay]);
  expect([1, 2, 3].map((day) => lines(days[day].top))).toEqual([
    ["Nhận phòng 15:00 Gracery"], ["Ở Gracery"], ["Trả phòng 11:00 Gracery"],
  ]);
  // Began before the trip and never ends on it.
  const long = placeBookings(three, [{ ...stay, start_date: "2027-01-01", end_date: "2027-01-20" }]).days;
  expect([1, 2, 3].map((day) => lines(long[day].top))).toEqual([["Ở Gracery"], ["Ở Gracery"], ["Ở Gracery"]]);
});

it("puts other bookings between the stops by time", () => {
  const on = (time?: string) => item("ticket", { title: `Vé ${time}`, start_date: "2027-01-05", start_time: time });
  const { days } = placeBookings(three, [on("15:00"), on("08:00"), on("10:30"), on("09:00"), on(undefined)]);
  expect(lines(days[1].before.a)).toEqual(["08:00 Vé 08:00"]);
  expect(lines(days[1].before.b)).toEqual(["09:00 Vé 09:00", "10:30 Vé 10:30"]);
  expect(lines(days[1].before[""])).toEqual(["15:00 Vé 15:00"]);
  expect(lines(days[1].top)).toEqual(["Vé undefined"]);
});

it("shows an overnight flight on both days, and nothing outside the trip", () => {
  const flight = { title: "VN655", from_place: "SGN", to_place: "SIN", start_time: "23:30", end_time: "02:10" };
  const inside = placeBookings(three, [item("flight", { ...flight, start_date: "2027-01-05", end_date: "2027-01-06" })]).days;
  expect(lines(inside[1].before[""])).toEqual(["23:30 VN655, SGN đến SIN"]);
  expect(lines(inside[2].before.c)).toEqual(["02:10 VN655 tới SIN"]);
  const early = placeBookings(three, [item("flight", { ...flight, start_date: "2027-01-04", end_date: "2027-01-05" })]).days;
  expect(lines(early[1].before.a)).toEqual(["02:10 VN655 tới SIN"]);
  const out = placeBookings(three, [item("flight", { ...flight, start_date: "2027-02-04" })]).days;
  expect(Object.values(out).every((day) => !day.top.length && !Object.keys(day.before).length)).toBe(true);
});

it("marks the stop a booking belongs to", () => {
  const meal = (extra: Partial<Extra>) => item("meal", { stop_id: "b", start_date: "2027-01-05", ...extra });
  const mark = (extra: Partial<Extra>) => {
    const { text, moved } = placeBookings(three, [meal(extra)]).marks.b[0];
    return [text, moved];
  };
  expect(mark({ start_time: "12:00" })).toEqual(["Đã đặt", false]);
  expect(mark({ start_time: "12:30" })).toEqual(["Đã đặt 12:30", false]);
  expect(mark({ start_date: undefined })).toEqual(["Đã đặt", false]);
  expect(mark({ pending: true })).toEqual(["Định đặt", false]);
  expect(mark({ start_date: "2027-01-06", start_time: "18:30" })).toEqual(["Đã đặt 6/1, 18:30", true]);
  // The stop is gone: an ordinary line again.
  const { marks, days } = placeBookings(three, [meal({ stop_id: "gone", start_time: "08:00" })]);
  expect(marks).toEqual({});
  expect(lines(days[1].before.a)).toEqual(["08:00 meal"]);
});

const priced = trip([
  [stop("a", "09:00", { price_min: 10, price_max: 20 }), stop("b", "12:00", { price_min: 8 }), stop("free", "13:00", { price_min: 0, price_max: 0 })],
  [stop("c", "10:00")],
]);

it("adds up what one person pays", () => {
  const cost = tripCost(
    priced,
    [
      item("stay", { title: "Gracery", amount: 300, currency: "SGD" }),
      item("flight", { amount: 2_000_000, currency: "VND", per_person: true }),
      item("expense", { title: "Taxi", amount: 200_000 }),
      item("ticket", { title: "Vịnh" }),
    ],
    2,
  );
  expect(cost.kinds.map(({ name, sum }) => [name, sum])).toEqual([
    ["Chỗ ở", { SGD: 150 }],
    ["Đi lại", { VND: 2_000_000 }],
    ["Tham quan", { SGD: 23 }],
    ["Khác", { VND: 100_000 }],
  ]);
  expect(cost.tables.map(({ day, sum, missing }) => [day, sum, missing])).toEqual([
    [1, { SGD: 23 }, 0],
    [2, {}, 1],
    [undefined, { SGD: 150, VND: 2_100_000 }, 1],
  ]);
  expect(cost.total).toEqual({ SGD: 173, VND: 2_100_000 });
  expect(cost.missing).toBe(2);
  // 173 × 20.000 + 2.100.000
  expect(roughly(cost.total, priced.money)).toBe("~5.560.000đ");
  expect(roughly(times(cost.total, 2), priced.money)).toBe("~11.120.000đ");
  expect(abroad(cost.total, priced.money)).toBe("~278 SGD");
  expect(shortTotal(cost.total, priced.money)).toBe("~5,6 triệu/người");
});

it("counts a booked stop once", () => {
  const booked = item("meal", { stop_id: "a", amount: 60, currency: "SGD" });
  expect(tripCost(priced, [booked], 2).total).toEqual({ SGD: 38 });
  // No price on the booking: the guess for the stop stays, and nothing is missing twice.
  const open = tripCost(priced, [{ ...booked, amount: undefined }, item("ticket", { stop_id: "c" })], 2);
  expect(open.total).toEqual({ SGD: 23 });
  expect(open.missing).toBe(1);
  expect(open.tables[0].rows[0]).toMatchObject({ stop: "a", name: "Điểm a", sum: { SGD: 15 }, item: { kind: "meal" } });
  // The stop was taken out of the plan, the booking still costs money.
  expect(tripCost(priced, [{ ...booked, stop_id: "gone" }], 1).total).toEqual({ SGD: 83 });
});

it("puts each cost in the day it is for", () => {
  const { tables } = tripCost(
    priced,
    [
      item("flight", { title: "VN655", start_date: "2027-01-05", start_time: "10:30", amount: 100, currency: "SGD" }),
      item("ticket", { title: "Hôm trước", start_date: "2027-01-04", amount: 10, currency: "SGD" }),
      item("stay", { title: "Gracery", start_date: "2027-01-05", amount: 10, currency: "SGD" }),
      item("expense", { title: "Taxi", start_date: "2027-01-06", amount: 10, currency: "SGD" }),
      item("meal", { title: "Bàn trưa", stop_id: "b", amount: 40, currency: "SGD" }),
      item("meal", { title: "Phòng riêng", stop_id: "b", amount: 6, currency: "SGD" }),
    ],
    1,
  );
  expect(tables.map(({ day, rows }) => [day, rows.map(({ name }) => name)])).toEqual([
    [1, ["Điểm a", "VN655", "Bàn trưa", "Phòng riêng", "Điểm free"]],
    [2, ["Điểm c", "Taxi"]],
    [undefined, ["Hôm trước", "Gracery"]],
  ]);
  expect(tables[0].sum).toEqual({ SGD: 161 });
  expect(tripCost(three, [], 1).tables.map(({ day }) => day)).toEqual([1, 2]);
});

it("keeps currencies apart without a rate, and knows when no price is known", () => {
  const plain = { ...priced, money: { currency: "SGD" } };
  const { total } = tripCost(plain, [item("expense", { amount: 200_000 })], 1);
  expect(roughly(total, plain.money)).toBe("~200.000đ + 23 SGD");
  expect(shortTotal(total, plain.money)).toBe("~200.000đ + 23 SGD/người");
  expect(abroad(total, plain.money)).toBeUndefined();
  expect(tripCost(three, [], 2).known).toBe(false);
  expect(tripCost(trip([[stop("f", "09:00", { price_min: 0, price_max: 0 })]]), [], 2).known).toBe(true);
});
