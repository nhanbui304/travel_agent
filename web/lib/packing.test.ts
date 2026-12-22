import { expect, it } from "vitest";
import { byGroup, starterList, type PackingItem } from "./packing";
import { parseTrip, type TripData } from "./trip";

const trip = (request: TripData["request"], stops: string[] = [], days = 3) =>
  parseTrip({
    id: "t",
    request,
    itinerary: { days: Array.from({ length: days }, (_, n) => ({ day_number: n + 1, activities: n ? [] : stops.map((title, id) => ({ id: String(id), title })) })) },
  });
const titles = (...args: Parameters<typeof starterList>) => starterList(...args).map((thing) => thing.title);

it("suits a trip in the country by motorbike", () => {
  const list = titles(trip({ destination: "Đà Lạt", transport: "motorbike" }), [], { 1: { min: 14, max: 22, rain: 70 } });
  expect(list).toEqual(expect.arrayContaining(["Căn cước công dân", "Bằng lái xe máy", "Quần áo cho 3 ngày", "Áo ấm", "Áo mưa hoặc dù, dự báo có mưa"]));
  expect(list.join()).not.toMatch(/Hộ chiếu|ổ cắm|Đồ bơi|Vé máy bay/);
});

it("suits a flight abroad", () => {
  const list = titles(trip({ destination: "Singapore", currency: "SGD" }, ["Chùa Răng Phật", "Bãi biển Palawan"]), [{ id: "f", kind: "flight", title: "VN 655" }]);
  expect(list).toEqual(expect.arrayContaining(["Hộ chiếu còn hạn trên 6 tháng", "Tiền mặt SGD", "Đầu chuyển ổ cắm", "Vé máy bay", "Đồ bơi và khăn", "Pin dự phòng, để trong hành lý xách tay"]));
  expect(list.join()).toMatch(/kín vai/);
  expect(list).not.toContain("Căn cước công dân");
});

it("fits in one request, with nothing twice", () => {
  const list = titles(trip({ destination: "Singapore", currency: "SGD", transport: "car" }, ["Chùa", "Bãi biển"], 1), [], { 1: { min: 5, max: 9, rain: 90 } });
  expect(list.length).toBeLessThanOrEqual(60);
  expect(new Set(list).size).toBe(list.length);
  expect(list).not.toContain("Đồ ngủ");
});

it("keeps groups in the order they came", () => {
  const thing = (id: string, group?: string): PackingItem => ({ id, kind: "packing", title: id, group });
  expect(byGroup([thing("a", "Thuốc"), thing("b"), thing("c", "Thuốc")]).map(([name, list]) => [name, list.length])).toEqual([["Thuốc", 2], ["Đồ khác", 1]]);
});
