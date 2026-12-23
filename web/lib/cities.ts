import { fileName } from "./plan";

export type City = {
  name: string;
  lon: number;
  lat: number;
  /** Other names people type for it. */
  also?: string[];
  /** Has a sign on the home page's map: 1 always, 2 only where there is room. */
  sign?: 1 | 2;
  /** Two letters. Left out for Việt Nam. */
  country?: string;
};

/** Destinations whose place on the map is known. Any other one is fine for a trip, the map just stays where it is. */
export const CITIES: City[] = [
  { name: "Hà Nội", lon: 105.84, lat: 21.03, sign: 1 },
  { name: "Sa Pa", lon: 103.84, lat: 22.34, sign: 1 },
  { name: "Huế", lon: 107.59, lat: 16.46, sign: 1 },
  { name: "Hà Giang", lon: 104.98, lat: 22.82, sign: 2 },
  { name: "Hạ Long", lon: 107.05, lat: 20.95, sign: 2 },
  { name: "Ninh Bình", lon: 105.97, lat: 20.25, sign: 2 },
  { name: "Đà Nẵng", lon: 108.21, lat: 16.05, sign: 2 },
  { name: "Quy Nhơn", lon: 109.22, lat: 13.78, sign: 2 },
  { name: "Đà Lạt", lon: 108.44, lat: 11.94, sign: 2 },
  { name: "Cần Thơ", lon: 105.78, lat: 10.03, sign: 2 },
  { name: "Phú Quốc", lon: 103.98, lat: 10.22, sign: 2 },
  { name: "TP HCM", lon: 106.7, lat: 10.78, also: ["Hồ Chí Minh", "Sài Gòn"] },
  { name: "Vũng Tàu", lon: 107.08, lat: 10.35 },
  { name: "Hội An", lon: 108.33, lat: 15.88 },
  { name: "Nha Trang", lon: 109.19, lat: 12.24 },
  { name: "Hải Phòng", lon: 106.68, lat: 20.86 },
  { name: "Cát Bà", lon: 107.05, lat: 20.73 },
  { name: "Mộc Châu", lon: 104.64, lat: 20.84 },
  { name: "Mai Châu", lon: 105.09, lat: 20.66 },
  { name: "Mù Cang Chải", lon: 104.09, lat: 21.85 },
  { name: "Điện Biên Phủ", lon: 103.02, lat: 21.39 },
  { name: "Lào Cai", lon: 103.97, lat: 22.48 },
  { name: "Yên Bái", lon: 104.87, lat: 21.7 },
  { name: "Cao Bằng", lon: 106.26, lat: 22.67 },
  { name: "Lạng Sơn", lon: 106.76, lat: 21.85 },
  { name: "Thái Nguyên", lon: 105.84, lat: 21.59 },
  { name: "Tam Đảo", lon: 105.65, lat: 21.46 },
  { name: "Thanh Hóa", lon: 105.78, lat: 19.81 },
  { name: "Sầm Sơn", lon: 105.9, lat: 19.74 },
  { name: "Vinh", lon: 105.68, lat: 18.67 },
  { name: "Cửa Lò", lon: 105.72, lat: 18.81 },
  { name: "Hà Tĩnh", lon: 105.9, lat: 18.34 },
  { name: "Đồng Hới", lon: 106.6, lat: 17.47 },
  { name: "Đông Hà", lon: 107.1, lat: 16.82 },
  { name: "Quảng Ngãi", lon: 108.8, lat: 15.12 },
  { name: "Lý Sơn", lon: 109.12, lat: 15.38 },
  { name: "Kon Tum", lon: 108, lat: 14.35 },
  { name: "Măng Đen", lon: 108.29, lat: 14.6 },
  { name: "Pleiku", lon: 108, lat: 13.98 },
  { name: "Buôn Ma Thuột", lon: 108.04, lat: 12.67 },
  { name: "Tuy Hòa", lon: 109.3, lat: 13.09 },
  { name: "Phú Yên", lon: 109.3, lat: 13.09 },
  { name: "Cam Ranh", lon: 109.16, lat: 11.92 },
  { name: "Phan Rang", lon: 108.99, lat: 11.57 },
  { name: "Phan Thiết", lon: 108.1, lat: 10.93 },
  { name: "Mũi Né", lon: 108.28, lat: 10.94 },
  { name: "Bảo Lộc", lon: 107.81, lat: 11.55 },
  { name: "Tây Ninh", lon: 106.1, lat: 11.31 },
  { name: "Côn Đảo", lon: 106.6, lat: 8.69 },
  { name: "Mỹ Tho", lon: 106.36, lat: 10.36 },
  { name: "Bến Tre", lon: 106.38, lat: 10.24 },
  { name: "Vĩnh Long", lon: 105.97, lat: 10.25 },
  { name: "Long Xuyên", lon: 105.44, lat: 10.39 },
  { name: "Châu Đốc", lon: 105.12, lat: 10.7 },
  { name: "Rạch Giá", lon: 105.08, lat: 10.01 },
  { name: "Hà Tiên", lon: 104.49, lat: 10.38 },
  { name: "Sóc Trăng", lon: 105.97, lat: 9.6 },
  { name: "Bạc Liêu", lon: 105.72, lat: 9.29 },
  { name: "Cà Mau", lon: 105.15, lat: 9.18 },
  { name: "Singapore", lon: 103.82, lat: 1.35, country: "SG" },
  { name: "Hong Kong", lon: 114.17, lat: 22.32, also: ["Hồng Kông"], country: "HK" },
  { name: "Bangkok", lon: 100.5, lat: 13.76, country: "TH" },
  { name: "Chiang Mai", lon: 98.98, lat: 18.79, country: "TH" },
  { name: "Phuket", lon: 98.39, lat: 7.88, country: "TH" },
  { name: "Kuala Lumpur", lon: 101.69, lat: 3.14, country: "MY" },
  { name: "Bali", lon: 115.19, lat: -8.41, country: "ID" },
  { name: "Seoul", lon: 126.98, lat: 37.57, country: "KR" },
  { name: "Busan", lon: 129.08, lat: 35.18, country: "KR" },
  { name: "Tokyo", lon: 139.69, lat: 35.68, country: "JP" },
  { name: "Osaka", lon: 135.5, lat: 34.69, country: "JP" },
  { name: "Kyoto", lon: 135.77, lat: 35.01, country: "JP" },
  { name: "Đài Bắc", lon: 121.56, lat: 25.03, also: ["Taipei"], country: "TW" },
  { name: "Paris", lon: 2.35, lat: 48.86, country: "FR" },
  { name: "London", lon: -0.13, lat: 51.51, country: "GB" },
];

/** "ho-chi-minh" from "TP. Hồ Chí Minh". */
const plain = (text: string) => fileName(text).replace(/^(thanh-pho|tp|tinh)-/, "");
const byName = new Map(CITIES.flatMap((city) => [city.name, ...(city.also ?? [])].map((name) => [plain(name), city])));

/** The city with exactly this name, with or without accents. */
export const findCity = (text: string): City | null => byName.get(plain(text)) ?? null;
