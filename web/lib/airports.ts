import { findCity } from "./cities";
import type { Trip } from "./trip";

export type Airport = { code: string; city: string; lat: number; lon: number; abroad?: string };

const VIETNAM: [string, string, number, number][] = [
  ["SGN", "TP HCM (Tân Sơn Nhất)", 10.82, 106.65],
  ["HAN", "Hà Nội (Nội Bài)", 21.22, 105.8],
  ["DAD", "Đà Nẵng", 16.04, 108.2],
  ["CXR", "Nha Trang (Cam Ranh)", 11.99, 109.22],
  ["PQC", "Phú Quốc", 10.17, 103.99],
  ["DLI", "Đà Lạt (Liên Khương)", 11.75, 108.37],
  ["HPH", "Hải Phòng (Cát Bi)", 20.82, 106.72],
  ["VDO", "Quảng Ninh (Vân Đồn)", 21.12, 107.41],
  ["HUI", "Huế (Phú Bài)", 16.4, 107.7],
  ["UIH", "Quy Nhơn (Phù Cát)", 13.95, 109.04],
  ["VCA", "Cần Thơ", 10.08, 105.71],
  ["VII", "Vinh", 18.74, 105.67],
  ["THD", "Thanh Hóa (Thọ Xuân)", 19.9, 105.47],
  ["VDH", "Đồng Hới", 17.52, 106.59],
  ["VCL", "Chu Lai", 15.41, 108.7],
  ["PXU", "Pleiku", 14, 108.02],
  ["BMV", "Buôn Ma Thuột", 12.67, 108.12],
  ["TBB", "Tuy Hòa", 13.05, 109.33],
  ["VCS", "Côn Đảo", 8.73, 106.63],
  ["DIN", "Điện Biên", 21.4, 103.01],
  ["VKG", "Rạch Giá", 9.96, 105.13],
  ["CAH", "Cà Mau", 9.18, 105.18],
];

const ABROAD: [string, string, string, number, number][] = [
  ["SIN", "Singapore (Changi)", "Singapore", 1.36, 103.99],
  ["BKK", "Bangkok (Suvarnabhumi)", "Thái Lan", 13.69, 100.75],
  ["DMK", "Bangkok (Don Mueang)", "Thái Lan", 13.91, 100.61],
  ["CNX", "Chiang Mai", "Thái Lan", 18.77, 98.96],
  ["HKT", "Phuket", "Thái Lan", 8.11, 98.32],
  ["KUL", "Kuala Lumpur", "Malaysia", 2.75, 101.71],
  ["PEN", "Penang", "Malaysia", 5.3, 100.28],
  ["BKI", "Kota Kinabalu", "Malaysia", 5.94, 116.05],
  ["DPS", "Bali (Denpasar)", "Indonesia", -8.75, 115.17],
  ["CGK", "Jakarta", "Indonesia", -6.13, 106.66],
  ["YIA", "Yogyakarta", "Indonesia", -7.9, 110.06],
  ["MNL", "Manila", "Philippines", 14.51, 121.02],
  ["CEB", "Cebu", "Philippines", 10.31, 123.98],
  ["MPH", "Boracay (Caticlan)", "Philippines", 11.92, 121.95],
  ["KTI", "Phnom Penh", "Campuchia", 11.36, 104.92],
  ["SAI", "Siem Reap", "Campuchia", 13.37, 104.22],
  ["VTE", "Viêng Chăn", "Lào", 17.99, 102.56],
  ["LPQ", "Luang Prabang", "Lào", 19.9, 102.16],
  ["HKG", "Hong Kong", "Hong Kong, Ma Cao, Đài Loan", 22.31, 113.91],
  ["MFM", "Ma Cao", "Hong Kong, Ma Cao, Đài Loan", 22.15, 113.59],
  ["TPE", "Đài Bắc (Đào Viên)", "Hong Kong, Ma Cao, Đài Loan", 25.08, 121.23],
  ["RMQ", "Đài Trung", "Hong Kong, Ma Cao, Đài Loan", 24.26, 120.62],
  ["KHH", "Cao Hùng", "Hong Kong, Ma Cao, Đài Loan", 22.58, 120.35],
  ["NRT", "Tokyo (Narita)", "Nhật Bản", 35.77, 140.39],
  ["HND", "Tokyo (Haneda)", "Nhật Bản", 35.55, 139.78],
  ["KIX", "Osaka (Kansai)", "Nhật Bản", 34.43, 135.24],
  ["NGO", "Nagoya", "Nhật Bản", 34.86, 136.81],
  ["FUK", "Fukuoka", "Nhật Bản", 33.59, 130.45],
  ["CTS", "Sapporo", "Nhật Bản", 42.78, 141.69],
  ["ICN", "Seoul (Incheon)", "Hàn Quốc", 37.46, 126.44],
  ["PUS", "Busan", "Hàn Quốc", 35.18, 128.94],
  ["CJU", "Jeju", "Hàn Quốc", 33.51, 126.49],
  ["SYD", "Sydney", "Úc", -33.95, 151.18],
  ["MEL", "Melbourne", "Úc", -37.67, 144.84],
  ["LHR", "London (Heathrow)", "Châu Âu", 51.47, -0.45],
  ["EDI", "Edinburgh", "Châu Âu", 55.95, -3.37],
  ["CDG", "Paris (Charles de Gaulle)", "Châu Âu", 49.01, 2.55],
  ["NCE", "Nice", "Châu Âu", 43.66, 7.22],
  ["FCO", "Rome", "Châu Âu", 41.8, 12.25],
  ["VCE", "Venice", "Châu Âu", 45.5, 12.35],
  ["MXP", "Milan", "Châu Âu", 45.63, 8.72],
  ["BER", "Berlin", "Châu Âu", 52.36, 13.5],
  ["MUC", "Munich", "Châu Âu", 48.35, 11.79],
  ["BCN", "Barcelona", "Châu Âu", 41.3, 2.08],
  ["MAD", "Madrid", "Châu Âu", 40.47, -3.56],
  ["ZRH", "Zurich", "Châu Âu", 47.46, 8.55],
  ["JFK", "New York (JFK)", "Mỹ", 40.64, -73.78],
  ["LAX", "Los Angeles", "Mỹ", 33.94, -118.41],
  ["SFO", "San Francisco", "Mỹ", 37.62, -122.38],
  ["DXB", "Dubai", "UAE", 25.25, 55.36],
  ["AUH", "Abu Dhabi", "UAE", 24.43, 54.65],
];

export const AIRPORTS: Airport[] = [
  ...VIETNAM.map(([code, city, lat, lon]) => ({ code, city, lat, lon })),
  ...ABROAD.map(([code, city, abroad, lat, lon]) => ({ code, city, lat, lon, abroad })),
];
export const COUNTRIES = [...new Set(AIRPORTS.flatMap(({ abroad }) => abroad ?? []))];

/** With only a few flights a week, so worth flying to only when it is right there. */
const SMALL = new Set(["DIN", "VKG", "CAH", "VCL", "PXU", "TBB", "VDO", "THD"]);
const SMALL_REACH_KM = 60;

type Spot = { lat: number; lon: number };

export function km(a: Spot, b: Spot): number {
  const rad = Math.PI / 180;
  const x = (b.lon - a.lon) * Math.cos(((a.lat + b.lat) / 2) * rad);
  return 6371 * rad * Math.hypot(x, b.lat - a.lat);
}

/** The middle of the trip: of its stops, or of the city while there are none, or of the places that were found for it. */
export function middleOf(trip: Trip): Spot | undefined {
  const placed = (spots: Partial<Spot>[]) => spots.filter((spot) => spot.lat !== undefined && spot.lon !== undefined);
  const stops = placed(trip.days.flatMap((day) => day.activities));
  const city = stops.length ? null : findCity(trip.destination);
  if (city) return city;
  const spots = stops.length ? stops : placed(trip.options);
  if (!spots.length) return undefined;
  const middle = (values: number[]) => values.sort((a, b) => a - b)[Math.floor(values.length / 2)];
  return { lat: middle(spots.map((spot) => spot.lat!)), lon: middle(spots.map((spot) => spot.lon!)) };
}

/** The airport to land at. Undefined when no known one is within a few hours by road. */
export function airportNear(trip: Trip): Airport | undefined {
  const at = middleOf(trip);
  if (!at) return undefined;
  const nearest = AIRPORTS.filter((airport) => !SMALL.has(airport.code) || km(airport, at) < SMALL_REACH_KM).reduce((best, airport) => (km(airport, at) < km(best, at) ? airport : best));
  return km(nearest, at) <= 300 ? nearest : undefined;
}
