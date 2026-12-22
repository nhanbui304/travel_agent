import { describe, expect, it } from "vitest";
import { priceLines } from "./money";
import { formatPrice, parseTrip } from "./trip";

const SGD = { currency: "SGD", rate: 20000 };

describe("priceLines", () => {
  it("shows the local price with dong under it", () => {
    expect(priceLines(5, 8, SGD)).toEqual({ main: "5–8 SGD", vnd: "khoảng 100.000–160.000đ" });
    expect(priceLines(5, undefined, SGD)).toEqual({ main: "5 SGD", vnd: "khoảng 100.000đ" });
    expect(priceLines(1200, 1500, { currency: "JPY", rate: 165.3 })).toEqual({
      main: "1.200–1.500 JPY",
      vnd: "khoảng 200.000–250.000đ",
    });
  });
  it("rounds small amounts to a thousand dong", () => {
    expect(priceLines(3, 3, { currency: "HKD", rate: 3333 })?.vnd).toBe("khoảng 10.000đ");
    expect(priceLines(1, 1, { currency: "KRW", rate: 19 })?.vnd).toBe("khoảng 1.000đ");
  });
  it("keeps prices in dong as they were", () => {
    expect(priceLines(50000, 80000, { currency: "VND" })).toEqual({ main: formatPrice(50000, 80000) });
    expect(priceLines(50000, 80000, { currency: "VND", rate: 5 })?.vnd).toBeUndefined();
  });
  it("says nothing about dong for what is free or without a usable rate", () => {
    expect(priceLines(0, 0, SGD)).toEqual({ main: "Miễn phí" });
    for (const rate of [undefined, 0, -1, NaN]) expect(priceLines(5, 8, { currency: "SGD", rate })).toEqual({ main: "5–8 SGD" });
    expect(priceLines(undefined, undefined, SGD)).toBeUndefined();
  });
});

it("reads the money of a trip, and dong for one from before", () => {
  const of = (request: object) => parseTrip({ id: "t", request, itinerary: {} }).money;
  expect(of({ currency: "SGD", rate: 20000, rate_date: "2026-12-22" })).toEqual({
    currency: "SGD",
    rate: 20000,
    rateDate: "2026-12-22",
  });
  expect(of({}).currency).toBe("VND");
  expect(of({ currency: "SGD", rate: null }).rate).toBeUndefined();
});
