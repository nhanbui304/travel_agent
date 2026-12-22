import { afterEach, describe, expect, it, vi } from "vitest";
import { loadTrip } from "./api";
import { dayPart, extraDescription, formatKm, formatRating, httpsUrl, parseTrip, photoUrl, tripSummary } from "./trip";

const minimal = {
  id: "t1",
  request: { destination: "Vũng Tàu" },
  itinerary: { days: [{ day_number: 1, activities: [{ title: "Bãi Sau" }] }] },
};

afterEach(() => vi.unstubAllGlobals());

describe("parseTrip", () => {
  it("fills in what an old trip does not have", () => {
    const trip = parseTrip(minimal);
    expect(trip.destination).toBe("Vũng Tàu");
    expect(trip.days[0].legs).toEqual([]);
    expect(trip.days[0].warnings).toEqual([]);
    expect(trip.days[0].activities[0].start_time).toBeUndefined();
    expect(trip.options).toEqual([]);
  });

  it("accepts a trip with no days", () => {
    expect(parseTrip({ id: "t1", request: {}, itinerary: {} }).days).toEqual([]);
  });

  it("rejects something that is not a trip", () => {
    expect(() => parseTrip(null)).toThrow();
    expect(() => parseTrip({ id: "t1" })).toThrow();
  });
});

describe("formatting", () => {
  it("writes numbers the Vietnamese way", () => {
    expect(formatKm(3.4)).toBe("3,4 km");
    expect(formatRating(4.5, 1234)).toBe("4,5 (1,2k)");
    expect(formatRating(4, undefined)).toBe("4,0");
  });

  it("only lets https images through", () => {
    expect(httpsUrl("https://a.com/x.jpg")).toBe("https://a.com/x.jpg");
    expect(httpsUrl("http://a.com/x.jpg")).toBeUndefined();
    expect(httpsUrl("javascript:alert(1)")).toBeUndefined();
    expect(httpsUrl(undefined)).toBeUndefined();
  });
});

describe("loadTrip", () => {
  const respond = (status: number, body: unknown) =>
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));

  it("returns the trip", async () => {
    respond(200, minimal);
    expect(await loadTrip("t1")).toMatchObject({ status: "ok", data: { id: "t1" } });
  });

  it("tells a missing trip from a failure", async () => {
    respond(404, {});
    expect(await loadTrip("t1")).toEqual({ status: "missing" });
    respond(503, {});
    expect(await loadTrip("t1")).toEqual({ status: "error" });
    respond(200, { nonsense: true });
    expect(await loadTrip("t1")).toEqual({ status: "error" });
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("offline"); }));
    expect(await loadTrip("t1")).toEqual({ status: "error" });
  });
});

describe("extraDescription", () => {
  const title = "Ăn sáng tại Quán Hủ tiếu mực";
  const location = "Quán Hủ tiếu mực";
  it("drops the echoed time, title and place name", () => {
    expect(extraDescription({ title, location, description: `07:30 ${title} | ${location}` })).toBe("");
    expect(extraDescription({ title, description: undefined })).toBe("");
  });
  it("keeps what the description adds", () => {
    expect(extraDescription({ title, description: `07:30 - ${title} | Gọi tô đặc biệt` })).toBe("Gọi tô đặc biệt");
    expect(extraDescription({ title, description: "Nên đi sớm" })).toBe("Nên đi sớm");
  });
});

describe("for the trip page", () => {
  it("sums a trip up with what is known", () => {
    const of = (request: object, days = 3) =>
      tripSummary(parseTrip({ id: "t", request, itinerary: { days: Array.from({ length: days }, () => ({})) } }));
    expect(of({ start_date: "2026-12-30", transport: "motorbike" })).toBe("30/12 đến 1/1, đi xe máy");
    expect(of({ start_date: "2026-12-30" }, 1)).toBe("30/12");
    expect(of({ transport: "?" })).toBe("3 ngày");
    expect(of({ transport: "transit" })).toBe("3 ngày, đi metro và đi bộ");
    expect(of({ transport: "taxi" })).toBe("3 ngày, đi taxi");
  });

  it("divides the day", () => {
    expect(["07:30", "11:00", "13:30", "18:00", undefined].map(dayPart)).toEqual(["Sáng", "Trưa", "Chiều", "Tối", undefined]);
  });

  it("asks Google for a photo of the right size and leaves other addresses alone", () => {
    expect(photoUrl("https://lh3.googleusercontent.com/p/a=w92-h92-k-no", 840, 380)).toBe(
      "https://lh3.googleusercontent.com/p/a=w840-h380-k-no",
    );
    expect(photoUrl("https://x.com/a=w92-h92.jpg", 840, 380)).toBe("https://x.com/a=w92-h92.jpg");
    expect(photoUrl("http://lh3.googleusercontent.com/a=w1-h1", 2, 2)).toBeUndefined();
  });
});
