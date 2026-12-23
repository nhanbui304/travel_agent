import { expect, it } from "vitest";
import { arrival, nextStop, todayOf } from "./late";
import { parseTrip } from "./trip";

const trip = parseTrip({
  id: "t",
  request: { destination: "Đà Lạt" },
  itinerary: {
    start_date: "2026-12-23",
    days: [
      { day_number: 1, activities: [] },
      {
        day_number: 2,
        activities: [
          { id: "a", title: "A", start_time: "07:00", end_time: "08:30" },
          { id: "b", title: "B" },
          { id: "c", title: "C", start_time: "10:00", end_time: "11:00" },
        ],
        legs: [[5, 1], [12, 3]],
      },
    ] as never,
  },
});
const day = trip.days[1];
const at = (hours: number, minutes: number) => new Date(2026, 11, 24, hours, minutes);

it("knows which day of the trip it is, by the clock of the phone", () => {
  expect(todayOf(trip, at(0, 5))).toBe(2);
  expect(todayOf(trip, at(23, 55))).toBe(2);
  expect(todayOf(trip, new Date(2026, 11, 25))).toBeUndefined();
});

it("guesses the stop they are on the way to", () => {
  expect(nextStop(day, null)).toBe("a");
  expect(nextStop(day, at(8, 10))).toBe("a");
  expect(nextStop(day, at(9, 0))).toBe("c");
  expect(nextStop(day, at(20, 0))).toBe("c");
});

it("works out when they get there", () => {
  expect(arrival(day, "a", 60)).toBe("08:00");
  expect(arrival(day, "a", at(8, 12))).toBe("08:15");
  // With the way there from the stop before.
  expect(arrival(day, "c", at(10, 30))).toBe("10:45");
  expect(arrival(day, "c", 20 * 60)).toBe("23:55");
});
