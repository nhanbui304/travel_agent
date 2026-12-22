import { findCity } from "./cities";
import type { Draft, Extra } from "./extras";
import type { Trip } from "./trip";
import type { DayWeather } from "./weather";

export type PackingItem = Extra & { kind: "packing" };
export const isPacking = (item: Extra): item is PackingItem => item.kind === "packing";

export const NO_GROUP = "Đồ khác";

/** In the order the groups were first used. */
export function byGroup(items: PackingItem[]): [string, PackingItem[]][] {
  const groups = new Map<string, PackingItem[]>();
  for (const item of items) {
    const name = item.group || NO_GROUP;
    groups.set(name, [...(groups.get(name) ?? []), item]);
  }
  return [...groups];
}

/** A first list for this very trip, to change afterwards. */
export function starterList(trip: Trip, items: Extra[], weather: Record<number, DayWeather> = {}): Draft[] {
  const nights = Math.max(trip.days.length - 1, 0);
  const forecast = Object.values(weather);
  const foreign = trip.money.currency !== "VND" || Boolean(findCity(trip.destination)?.country);
  const flying = items.some((item) => item.kind === "flight");
  const rainy = forecast.some(({ rain }) => (rain ?? 0) >= 50);
  const cold = forecast.some(({ min }) => min < 18);
  const words = trip.days.flatMap((day) => day.activities.map((stop) => `${stop.title} ${stop.location ?? ""}`)).join(" ").toLowerCase();
  const swimming = /(bãi biển|bãi tắm|tắm biển|beach|hồ bơi|công viên nước|lặn biển|đảo|suối)/.test(words);
  const praying = /(chùa|đền|nhà thờ|thánh đường|temple|mosque|church)/.test(words);

  const groups: [string, (string | false)[]][] = [
    [
      "Giấy tờ và tiền",
      [
        foreign ? "Hộ chiếu còn hạn trên 6 tháng" : "Căn cước công dân",
        foreign && "Visa hoặc tờ khai nhập cảnh, nếu nước đó cần",
        trip.transport === "motorbike" && "Bằng lái xe máy",
        flying && "Vé máy bay",
        foreign && trip.money.currency !== "VND" ? `Tiền mặt ${trip.money.currency}` : "Tiền mặt",
        "Thẻ ngân hàng",
        foreign && "Bảo hiểm du lịch",
      ],
    ],
    [
      "Quần áo",
      [
        `Quần áo cho ${trip.days.length} ngày`,
        `Đồ lót và vớ, ${nights + 2} bộ`,
        nights > 0 && "Đồ ngủ",
        "Giày đi bộ êm chân",
        cold && "Áo ấm",
        swimming && "Đồ bơi và khăn",
        praying && "Đồ kín vai và gối để vào chùa, nhà thờ",
        "Nón, kính mát",
      ],
    ],
    [
      "Đồ dùng",
      [
        "Sạc điện thoại",
        flying ? "Pin dự phòng, để trong hành lý xách tay" : "Pin dự phòng",
        foreign && "Đầu chuyển ổ cắm",
        foreign && "eSIM hoặc SIM du lịch",
        "Bàn chải, kem đánh răng",
        "Kem chống nắng",
        rainy ? "Áo mưa hoặc dù, dự báo có mưa" : "Áo mưa hoặc dù",
      ],
    ],
    ["Thuốc", ["Thuốc đang uống", "Thuốc đau bụng, hạ sốt", trip.transport === "car" && "Thuốc say xe", "Băng cá nhân"]],
  ];
  return groups.flatMap(([group, names]) =>
    names.filter((name) => name !== false).map((title) => ({ kind: "packing" as const, title, group, done: false })),
  );
}
