import { expect, it } from "vitest";
import { legUrl } from "./directions";

const from = { lat: 1.28, lon: 103.85 };
const to = { lat: 1.3, lon: 103.83 };
const mode = (transport: string, km: number) => new URL(legUrl(from, to, transport, km)!).searchParams.get("travelmode");

it("opens Google Maps between the two stops", () => {
  const url = new URL(legUrl(from, to, "transit", 6)!);
  expect(url.origin + url.pathname).toBe("https://www.google.com/maps/dir/");
  expect(Object.fromEntries(url.searchParams)).toEqual({
    api: "1",
    origin: "1.28,103.85",
    destination: "1.3,103.83",
    travelmode: "transit",
  });
});

it("walks what is near and drives a taxi", () => {
  expect(mode("transit", 0.8)).toBe("walking");
  expect(mode("transit", 1.2)).toBe("walking");
  expect(mode("walk", 6)).toBe("walking");
  expect(mode("taxi", 0.8)).toBe("driving");
  expect(mode("car", 6)).toBe("driving");
  expect(mode("motorbike", 6)).toBe("two-wheeler");
});

it("needs both places", () => {
  expect(legUrl({}, to, "transit", 6)).toBeUndefined();
  expect(legUrl(from, { lat: 1 }, "transit", 6)).toBeUndefined();
});

it("starts from where the phone is while on the way", () => {
  const url = new URL(legUrl(from, to, "motorbike", 6, true)!);
  expect(url.searchParams.has("origin")).toBe(false);
  expect(url.searchParams.get("destination")).toBe("1.3,103.83");
});
