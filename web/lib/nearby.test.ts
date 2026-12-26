import { expect, it } from "vitest";
import { besideTrip, readNearby, searchNear } from "./nearby";
import { isOf, spotKey, type Spot } from "./spots";
import { parseTrip } from "./trip";

const poi = (subclass: string, name: string | undefined, lon: number, lat: number, rank = 1) => ({
  geometry: { type: "Point", coordinates: [lon, lat] },
  properties: { subclass, name, rank },
});
const VIEW: [[number, number], [number, number]] = [[109, 13], [110, 14]];

it("reads only the chosen kinds inside the view, once, the best known first", () => {
  const spots = readNearby(
    [
      poi("supermarket", "Co.opmart", 109.3, 13.1, 5),
      poi("marketplace", "Chợ Tuy Hòa", 109.31, 13.09, 2),
      // The same one from the tile beside it.
      poi("supermarket", "Co.opmart", 109.30001, 13.10001, 5),
      poi("supermarket", "Xa", 111, 13.1),
      poi("supermarket", undefined, 109.3, 13.2),
      poi("hotel", "Sala", 109.3, 13.1),
      poi("constructor", "Lạ", 109.3, 13.1),
    ],
    ["market"],
    VIEW,
  );
  expect(spots.map(({ name, category, what }) => [name, category, what])).toEqual([
    ["Chợ Tuy Hòa", "market", "Chợ"],
    ["Co.opmart", "market", "Siêu thị"],
  ]);
});

it("keeps shops of one chain apart, and names those without a name", () => {
  const spots = readNearby([poi("convenience", "WinMart+", 109.3, 13.1), poi("convenience", "WinMart+", 109.4, 13.1), poi("convenience", undefined, 109.5, 13.1)], ["shop"], VIEW);
  expect(spots.map(({ name }) => name)).toEqual(["WinMart+", "WinMart+", "Cửa hàng tiện lợi"]);
  expect(new Set(spots.map(spotKey)).size).toBe(3);
});

it("shows no more than fit", () => {
  const many = Array.from({ length: 80 }, (_, n) => poi("hotel", `H${n}`, 109 + n / 100, 13.1, n));
  expect(readNearby(many, ["stay"], VIEW)).toHaveLength(30);
});

it("leaves out what is in the plan, not another shop of that name, and says how far it is", () => {
  const trip = parseTrip({
    id: "t",
    request: {},
    itinerary: { days: [{ day_number: 1, activities: [{ title: "Đi chợ", location: "Chợ Tuy Hòa", lat: 13.09, lon: 109.31 }] }] },
  });
  const spots = readNearby(
    [poi("supermarket", "WinMart xa", 109.5, 13.09), poi("marketplace", "Chợ Tuy Hòa", 109.3101, 13.0901), poi("marketplace", "Chợ Tuy Hòa", 109.35, 13.09)],
    ["market"],
    VIEW,
  );
  const beside = besideTrip(spots, trip, []);
  expect(beside.map(({ name, lon }) => [name, lon])).toEqual([["Chợ Tuy Hòa", 109.35], ["WinMart xa", 109.5]]);
  expect(beside[0].beside).toMatchObject({ name: "Chợ Tuy Hòa", day: 1 });
  expect(beside[0].beside!.km).toBeCloseTo(4.3, 0);
});

it("counts a museum among the sights for both kinds", () => {
  const museum = { name: "Bảo tàng Hải dương học", category: "sight", from: "trip" } as Spot;
  expect([isOf(museum, ["museum"]), isOf(museum, ["sight"]), isOf(museum, ["photo"])]).toEqual([true, true, false]);
});

it("searches Google Maps at the same place", () => {
  expect(searchNear("siêu thị", { lat: 13.1, lon: 109.3 }, 15)).toBe("https://www.google.com/maps/search/si%C3%AAu%20th%E1%BB%8B/@13.100000,109.300000,15z");
});

it("leaves out what the map files under the wrong kind, less strictly abroad", () => {
  const places = [poi("museum", "Ngộ quán", 109.3, 13.1), poi("museum", "Bảo tàng Lâm Đồng", 109.4, 13.1), poi("museum", "Louvre", 109.5, 13.1)];
  expect(readNearby(places, ["museum"], VIEW).map(({ name }) => name)).toEqual(["Bảo tàng Lâm Đồng"]);
  expect(readNearby(places, ["museum"], VIEW, false).map(({ name }) => name)).toEqual(["Bảo tàng Lâm Đồng", "Louvre"]);
});
