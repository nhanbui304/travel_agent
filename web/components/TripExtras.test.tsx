import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Extra } from "@/lib/extras";
import { forgetSearches } from "@/lib/travelSearch";
import type { TripData } from "@/lib/trip";
import TripEditor from "./TripEditor";

const live = vi.hoisted(() => ({ news: (() => {}) as (version: number | null) => void }));
const map = vi.hoisted(() => ({ props: {} as { sides: { key: string; price?: string }[]; onSide: (key: string) => void; onActivate: (key: string) => void } }));
vi.mock("./TripMap", () => ({
  default: (props: typeof map.props) => {
    map.props = props;
    return null;
  },
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/useTripLive", () => ({
  useTripLive: (_id: string, enabled: boolean, onNews: typeof live.news) => {
    if (enabled) live.news = onNews;
    return [];
  },
}));
vi.mock("@/lib/supabase/session", () => ({
  authHeaders: async () => ({ Authorization: "Bearer t" }),
  currentUser: async () => ({ id: "u1", email: "me@x.com", name: "Minh" }),
  signIn: vi.fn(),
}));

const trip = (role: "owner" | "view" = "owner"): TripData => ({
  id: "t1",
  version: 1,
  access: { role, sign_in_to_edit: false },
  request: { destination: "Vũng Tàu", start_date: "2027-01-05" },
  itinerary: {
    days: [
      { day_number: 1, activities: [{ id: "a", title: "Hải đăng", location: "Hải đăng", start_time: "09:00", lat: 10.33, lon: 107.07 }] },
      { day_number: 2, activities: [{ id: "b", title: "Bánh khọt", location: "Bánh khọt", start_time: "18:00", is_meal: true, price_min: 50000, price_max: 70000 }] },
    ],
  },
});
const STAY: Extra = {
  id: "s", kind: "stay", title: "Nhà bà Tư", start_date: "2027-01-05", start_time: "14:00", end_date: "2027-01-06",
  code: "ABC123", amount: 800_000, currency: "VND", lat: 10.34, lon: 107.08,
};

let answers: Record<string, { status?: number; body: object }[]>;
let sent: { call: string; body: Record<string, unknown> }[];
const sentTo = (call: string) => sent.filter((request) => request.call === call);

beforeEach(() => {
  forgetSearches();
  answers = { "GET /extras": [{ body: { items: [STAY], people: 2 } }] };
  sent = [];
  localStorage.clear();
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const call = `${init?.method ?? "GET"} ${url.replace("/api/trips/t1", "")}`;
    sent.push({ call, body: init?.body ? JSON.parse(String(init.body)) : {} });
    const queue = answers[call] ?? [];
    const answer = (queue.length > 1 ? queue.shift() : queue[0]) ?? { status: 404, body: {} };
    return new Response(JSON.stringify(answer.body), { status: answer.status ?? 200 });
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const tab = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

it("shows bookings in their day and what the trip will cost", async () => {
  render(<TripEditor original={trip()} />);
  // 60.000 for the meal and half of 800.000 for the room.
  const total = await screen.findByRole("button", { name: /Dự kiến/ });
  expect(total.textContent).toContain("460.000đ");
  expect(map.props.sides).toEqual([{ key: "s", name: "Nhà bà Tư", icon: "stay", lat: 10.34, lon: 107.08 }]);

  fireEvent.click(screen.getByRole("button", { name: /Nhận phòng/ }));
  expect(screen.getByText("ABC123")).toBeTruthy();
  expect(screen.getByText("800.000đ cả nhóm")).toBeTruthy();

  tab("Chi phí");
  const rows = () => [...document.querySelectorAll(".cost-table tr")].map((row) => [...row.children].map((cell) => cell.textContent).join("|"));
  expect(rows()).toEqual([
    "Hoạt động|Loại|Mỗi người|Cả nhóm",
    "09:00 Hải đăng|Tham quan|Chưa rõ giá|",
    "Tổng ngày 1chưa gồm 1 mục chưa rõ giá|||",
    "Hoạt động|Loại|Mỗi người|Cả nhóm",
    "18:00 Bánh khọt|Ăn uống|~60.000đ|~120.000đ",
    "Tổng ngày 2||~60.000đ|~120.000đ",
    "Hoạt động|Loại|Mỗi người|Cả nhóm",
    " Nhà bà TưĐã đặt|Chỗ ở|400.000đ|800.000đ",
    "Tổng phần chung||~400.000đ|~800.000đ",
  ]);
  fireEvent.click(screen.getByRole("button", { name: "09:00 Hải đăng" }));
  expect(document.querySelector('.stop[data-stop="a"], [data-stop="a"]')).toBeTruthy();
  expect(document.querySelector(".cost-table")).toBeNull();
});

it("lays the parts over the map, but not while looking for a room", async () => {
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  const wide = () => document.querySelector(".trip")!.hasAttribute("data-wide");
  expect(wide()).toBe(false);
  for (const name of ["Chi phí", "Đồ mang", "Đặt chỗ"]) {
    tab(name);
    expect(wide()).toBe(true);
  }
  tab("Tìm chỗ ở");
  expect(wide()).toBe(false);
  fireEvent.click(document.querySelector(".finder > .link")!);
  expect(wide()).toBe(true);
  tab("Lịch trình");
  expect(wide()).toBe(false);
});

it("sorts bookings by kind or by day, and remembers which", async () => {
  const meal: Extra = { id: "m", kind: "meal", title: "Lẩu", start_date: "2027-01-05", start_time: "18:30", pending: true };
  answers["GET /extras"] = [{ body: { items: [STAY, meal], people: 2 } }];
  const page = render(<TripEditor original={trip()} />);
  tab("Đặt chỗ");
  await screen.findByText("Lẩu", { selector: ".booking strong" });
  const heads = () => [...document.querySelectorAll(".bookings h2")].map((head) => head.textContent);
  expect(heads()).toEqual(["Chỗ ở1", "Nhà hàng1"]);
  expect(document.querySelector(".booking.is-pending")!.textContent).toBe("Nhà hàngLẩu5/1, 18:30Chưa đặt");
  tab("Theo ngày");
  expect(heads()).toEqual(["Ngày 1, Thứ Ba, 5/12"]);
  page.unmount();
  render(<TripEditor original={trip()} />);
  tab("Đặt chỗ");
  await screen.findByText("Lẩu", { selector: ".booking strong" });
  expect(heads()).toEqual(["Ngày 1, Thứ Ba, 5/12"]);
});

it("adds a booking and keeps the form when that fails", async () => {
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  tab("Đặt chỗ");
  tab("Đã đặt rồi, tự ghi vào");
  fireEvent.click(screen.getByLabelText("Máy bay"));
  expect(screen.queryByLabelText("Địa chỉ")).toBeNull();
  type("Số hiệu chuyến bay", "VN 655");
  type("Đi từ", "SGN");
  type("Ngày đi", "2027-01-05");
  type(/^Link/, "vietnamairlines.com");
  answers["POST /extras"] = [
    { status: 503, body: { detail: "Chưa lưu được" } },
    { status: 201, body: { items: [{ id: "f", kind: "flight", title: "VN 655", start_date: "2027-01-05" }] } },
  ];
  fireEvent.click(screen.getByText("Lưu"));
  expect((await screen.findByRole("alert")).textContent).toBe("Chưa lưu được");
  expect(screen.getByLabelText<HTMLInputElement>("Số hiệu chuyến bay").value).toBe("VN 655");
  fireEvent.click(screen.getByText("Lưu"));
  expect(await screen.findByText("VN 655", { selector: ".booking strong" })).toBeTruthy();
  expect(sentTo("POST /extras")[1].body).toEqual({
    items: [{ kind: "flight", title: "VN 655", from_place: "SGN", start_date: "2027-01-05", link: "https://vietnamairlines.com" }],
  });
});

it("asks before it deletes a booking", async () => {
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  tab("Đặt chỗ");
  fireEvent.click(screen.getByText("Nhà bà Tư", { selector: ".booking strong" }));
  tab("Xóa");
  expect(sentTo("DELETE /extras/s")).toEqual([]);
  answers["DELETE /extras/s"] = [{ body: {} }];
  tab("Xóa hẳn");
  await waitFor(() => expect(document.querySelector(".booking")).toBeNull());
});

it("writes down a table for a stop of the plan", async () => {
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  tab("Ngày 2");
  fireEvent.click(screen.getByText("Bánh khọt", { selector: ".stop-name" }));
  tab("Ghi đặt chỗ");
  const value = (label: string) => screen.getByLabelText<HTMLInputElement>(label).value;
  expect([value("Tên"), value("Ngày"), value("Giờ"), value("Cho điểm nào trong lịch")]).toEqual(["Bánh khọt", "2027-01-06", "18:00", "b"]);
  answers["POST /extras"] = [{ status: 201, body: { items: [{ id: "m", kind: "meal", title: "Bánh khọt", stop_id: "b", start_date: "2027-01-06", start_time: "18:00" }] } }];
  fireEvent.click(screen.getByText("Lưu"));
  await waitFor(() => expect(sentTo("POST /extras")).toHaveLength(1));
  tab("Lịch trình");
  expect(await screen.findByRole("button", { name: "Đã đặt" })).toBeTruthy();
});

it("changes the number of people and adds another cost", async () => {
  render(<TripEditor original={trip()} />);
  fireEvent.click(await screen.findByRole("button", { name: /Dự kiến/ }));
  answers["PUT /people"] = [{ body: { people: 3 } }];
  fireEvent.click(screen.getByLabelText("Thêm một người"));
  expect(screen.getByText("3 người")).toBeTruthy();
  await waitFor(() => expect(sentTo("PUT /people")[0].body).toEqual({ people: 3 }));
  tab("Thêm khoản");
  type("Khoản gì", "Taxi");
  type("Bao nhiêu", "300000");
  type("Ngày", "2027-01-06");
  answers["POST /extras"] = [{ status: 201, body: { items: [{ id: "x", kind: "expense", title: "Taxi", amount: 300000, currency: "VND", start_date: "2027-01-06" }] } }];
  fireEvent.click(screen.getByText("Lưu"));
  const line = await screen.findByRole("row", { name: /^Taxi/ });
  expect(sentTo("POST /extras")[0].body.items).toEqual([{ kind: "expense", title: "Taxi", amount: 300000, currency: "VND", start_date: "2027-01-06" }]);
  expect(line.textContent).toBe(" TaxiKhác100.000đ300.000đ");
  expect(line.closest("table")!.querySelector("caption")!.textContent).toContain("Ngày 2");
  fireEvent.click(within(line).getByRole("button", { name: /^Sửa giá/ }));
  expect(screen.getByLabelText<HTMLSelectElement>("Ngày").value).toBe("2027-01-06");
});

it("finds a room, shows it on the map and keeps it as not booked yet", async () => {
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  tab("Đặt chỗ");
  tab("Tìm chỗ ở");
  answers["POST /stays"] = [{ body: { stays: [
    { name: "Xa", lat: 10.5, lon: 107.2, total: 900000, currency: "VND", amenities: [] },
    { name: "Gần", lat: 10.331, lon: 107.071, total: 1500000, per_night: 1500000, currency: "VND", amenities: [], link: "https://gan.example" },
  ] } }];
  tab("Xem giá ngay trong app");
  await screen.findByRole("heading", { name: "Gần" });
  expect(sentTo("POST /stays")[0].body).toEqual({ check_in: "2027-01-05", check_out: "2027-01-06", people: 2, area: "" });
  const names = () => [...document.querySelectorAll(".stay h3")].map((heading) => heading.textContent);
  expect(names()).toEqual(["Gần", "Xa"]);
  expect(map.props.sides.map(({ key, price }) => [key, price])).toEqual([["Xa", "900k"], ["Gần", "1,5tr"]]);
  tab("Rẻ nhất");
  expect(names()).toEqual(["Xa", "Gần"]);
  act(() => map.props.onSide("Gần"));
  expect(document.querySelector(".stay.is-hot h3")!.textContent).toBe("Gần");

  // Looking at the plan and back again does not lose what was found, or ask twice.
  tab("Lịch trình");
  tab("Đặt chỗ");
  expect(names()).toEqual(["Xa", "Gần"]);

  answers["POST /extras"] = [{ status: 201, body: { items: [{ id: "g", kind: "stay", title: "Gần", pending: true, start_date: "2027-01-05" }] } }];
  tab("Đưa Gần vào chuyến");
  expect(await screen.findByText("Chưa đặt")).toBeTruthy();
  expect(sentTo("POST /extras")[0].body.items).toEqual([
    { kind: "stay", title: "Gần", lat: 10.331, lon: 107.071, start_date: "2027-01-05", end_date: "2027-01-06", amount: 1500000, currency: "VND", link: "https://gan.example", pending: true },
  ]);
});

it("lists stays near the stops for free, on the map too, and keeps one", async () => {
  const stay = (name: string, km: number, more = {}) => ({ name, kind: "hotel", lat: 10.33 + km / 111, lon: 107.07, address: "", phone: "", ...more });
  answers["GET /open-stays"] = [{ body: { stays: [
    ...Array.from({ length: 11 }, (_, i) => stay(`Hotel ${i + 2}`, i + 2)),
    stay("Nhà Lá", 1, { kind: "homestay", address: "2 Hạ Long", phone: "+84912345678" }),
  ] } }];
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  tab("Đặt chỗ");
  tab("Tìm chỗ ở");
  await screen.findByRole("heading", { name: "Chỗ ở gần các điểm trong lịch" });
  const names = () => [...document.querySelectorAll(".stay h4")].map((heading) => heading.textContent);
  expect(names()).toEqual(["Nhà Lá", ...Array.from({ length: 9 }, (_, i) => `Hotel ${i + 2}`)]);
  expect(document.querySelector(".stay")!.textContent).toContain("HomestayCách các điểm 1 km2 Hạ Long");
  expect(screen.getByText("0912 345 678").getAttribute("href")).toBe("tel:+84912345678");
  const photos = screen.getByRole<HTMLAnchorElement>("link", { name: "Xem ảnh và giá của Nhà Lá trên Google Maps" });
  expect(decodeURIComponent(photos.href)).toMatch(/\/maps\/search\/Nhà Lá\/@10\.339\d+,107\.070000,17z$/);
  // Only those in the list are on the map, and without a price.
  await waitFor(() => expect(map.props.sides.map(({ key }) => key)).toEqual(names()));
  expect(map.props.sides[0]).toMatchObject({ found: true, price: undefined });

  tab("Xem thêm 2 chỗ");
  expect(map.props.sides).toHaveLength(12);
  tab("Homestay");
  expect(names()).toEqual(["Nhà Lá"]);
  expect(map.props.sides.map(({ key }) => key)).toEqual(["Nhà Lá"]);
  act(() => map.props.onSide("Nhà Lá"));
  expect(document.querySelector(".stay.is-hot h4")!.textContent).toBe("Nhà Lá");

  // With prices for a while, then back to this list.
  answers["POST /stays"] = [{ body: { stays: [{ name: "Có giá", lat: 10.3, lon: 107, total: 900000, currency: "VND", amenities: [] }] } }];
  tab("Xem giá ngay trong app");
  await screen.findByRole("heading", { name: "Có giá" });
  expect([names(), map.props.sides.map(({ price }) => price)]).toEqual([[], ["900k"]]);
  tab("Về danh sách gần lịch, chưa có giá");
  await screen.findByRole("heading", { name: "Nhà Lá" });
  await waitFor(() => expect(map.props.sides).toHaveLength(10));

  answers["POST /extras"] = [{ status: 201, body: { items: [{ id: "n", kind: "stay", title: "Nhà Lá", pending: true, start_date: "2027-01-05" }] } }];
  tab("Đưa Nhà Lá vào chuyến");
  expect(await screen.findByText("Chưa đặt")).toBeTruthy();
  expect(sentTo("POST /extras")[0].body.items).toEqual([expect.objectContaining({
    title: "Nhà Lá", address: "2 Hạ Long", start_date: "2027-01-05", end_date: "2027-01-06", note: "Điện thoại: 0912 345 678", pending: true,
  })]);
  expect(sentTo("POST /stays")).toHaveLength(1);
});

it("shows no list where the open data has nothing", async () => {
  answers["GET /open-stays"] = [{ body: { stays: [] } }];
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  tab("Đặt chỗ");
  tab("Tìm chỗ ở");
  await waitFor(() => expect(sentTo("GET /open-stays")).toHaveLength(1));
  expect(screen.queryByText(/Overture Maps|Chưa tải được/)).toBeNull();
});

it("picks a flight there, then one back, and keeps both", async () => {
  const flight = (number: string, more = {}) => ({
    numbers: [number], airlines: ["Vietnam Airlines"], from_place: "HAN", to_place: "SGN", start_date: "2027-01-05", start_time: "07:00",
    end_date: "2027-01-05", end_time: "09:10", minutes: 130, via: [], price: 3_000_000, currency: "VND", ...more,
  });
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  tab("Đặt chỗ");
  tab("Tìm vé máy bay");
  expect(screen.getByLabelText<HTMLSelectElement>("Đến").value).toBe("SGN");
  answers["POST /flights"] = [{ body: { flights: [flight("VN 201", { token: "tok" })] } }, { body: { flights: [flight("VN 280")] } }];
  tab("Xem giá ngay trong app");
  fireEvent.click(await screen.findByRole("button", { name: /^Chọn: VN 201/ }));
  await screen.findByText("Chọn chuyến về");
  expect(sentTo("POST /flights").map(({ body }) => body.token)).toEqual(["", "tok"]);
  answers["POST /extras"] = [{ status: 201, body: { items: [] } }];
  fireEvent.click(screen.getByRole("button", { name: /^Đưa vào chuyến: VN 280/ }));
  await waitFor(() => expect(sentTo("POST /extras")[0]?.body.items).toHaveLength(2));
  expect(localStorage.getItem("home-airport")).toBe("HAN");
});

it("says when nothing could be asked and leaves the way to Google", async () => {
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  tab("Đặt chỗ");
  tab("Tìm chỗ ở");
  answers["POST /stays"] = [{ status: 503, body: { detail: "Chưa tìm được lúc này." } }];
  tab("Xem giá ngay trong app");
  expect((await screen.findByRole("alert")).textContent).toBe("Chưa tìm được lúc này.");
  expect(screen.getByText<HTMLAnchorElement>("Google Hotels").href).toContain("google.com/travel");
});

it("opens other sites for rooms and flights without asking anything itself", async () => {
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  tab("Đặt chỗ");
  tab("Tìm chỗ ở");
  expect(screen.getByText<HTMLAnchorElement>("Booking.com").href).toContain("checkin=2027-01-05&checkout=2027-01-06&group_adults=2");
  type(/^Khu vực/, "Bãi Sau");
  expect(decodeURIComponent(screen.getByText<HTMLAnchorElement>("Airbnb").href)).toContain("/s/Bãi Sau, Vũng Tàu/homes");
  // Enter in a field must not cost a search.
  fireEvent.submit(screen.getByLabelText("Nhận phòng").closest("form")!);

  // What was booked there is written down with the dates looked for.
  tab("Đặt xong, ghi vào chuyến");
  type("Tên", "Nhà Lá");
  answers["POST /extras"] = [{ status: 201, body: { items: [{ id: "n", kind: "stay", title: "Nhà Lá", start_date: "2027-01-05" }] } }];
  fireEvent.click(screen.getByText("Lưu"));
  await screen.findByText("Nhà Lá", { selector: ".booking strong" });
  expect(sentTo("POST /extras")[0].body.items).toEqual([{ kind: "stay", title: "Nhà Lá", start_date: "2027-01-05", end_date: "2027-01-06" }]);

  tab("Tìm vé máy bay");
  expect(screen.getByText<HTMLAnchorElement>("Traveloka").href).toContain("ap=HAN.SGN&dt=5-1-2027.6-1-2027");
  type("Đến", "");
  expect(screen.queryByText("Traveloka")).toBeNull();
  expect([...sentTo("POST /stays"), ...sentTo("POST /flights")]).toEqual([]);
});

it("keeps the plan working when bookings cannot be loaded", async () => {
  answers["GET /extras"] = [{ status: 503, body: {} }, { body: { items: [STAY], people: 2 } }];
  render(<TripEditor original={trip()} />);
  tab("Chi phí");
  await screen.findByRole("alert");
  tab("Lịch trình");
  expect(screen.queryByRole("button", { name: /Dự kiến/ })).toBeNull();
  tab("Chi phí");
  tab("Thử lại");
  expect(await screen.findByText("Nhà bà Tư", { selector: ".costs *" })).toBeTruthy();
});

it("loads again when somebody else changed a booking", async () => {
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  answers["GET /extras"] = [{ body: { items: [{ ...STAY, title: "Nhà cô Ba" }], people: 2 } }];
  await act(async () => live.news(null));
  tab("Đặt chỗ");
  expect(await screen.findByText("Nhà cô Ba", { selector: ".booking strong" })).toBeTruthy();
});

it("shows nothing of this to someone who may only look", async () => {
  render(<TripEditor original={trip("view")} />);
  expect(screen.queryByRole("button", { name: "Đặt chỗ" })).toBeNull();
  await act(async () => {});
  expect(sentTo("GET /extras")).toEqual([]);
});

it("goes back to the plan when a stop on the map is chosen", async () => {
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  tab("Chi phí");
  act(() => map.props.onActivate("b"));
  expect(within(screen.getByRole("navigation", { name: "Phần của chuyến đi" })).getByText("Lịch trình").closest("button")!.getAttribute("aria-current")).toBe("page");
});

const thing = (id: string, title: string, more: Partial<Extra> = {}): Extra => ({ id, kind: "packing", title, group: "Đồ dùng", done: false, ...more });

it("starts the packing list with things for this trip", async () => {
  render(<TripEditor original={trip()} />);
  tab("Đồ mang");
  answers["POST /extras"] = [{ status: 201, body: { items: [thing("p", "Sạc điện thoại")] } }];
  fireEvent.click(await screen.findByText("Lấy danh sách soạn sẵn"));
  expect(await screen.findByText("Còn 1 món chưa bỏ vào vali")).toBeTruthy();
  const { items } = sentTo("POST /extras")[0].body as { items: Extra[] };
  expect(items.length).toBeGreaterThan(8);
  expect(items[0]).toEqual({ kind: "packing", title: "Căn cước công dân", group: "Giấy tờ và tiền", done: false });
});

it("ticks things off at once, and takes the tick back when it was not saved", async () => {
  answers["GET /extras"] = [{ body: { items: [thing("p", "Sạc"), thing("q", "Kem", { done: true })], people: 2 } }];
  render(<TripEditor original={trip()} />);
  tab("Đồ mang");
  const box = () => screen.getByLabelText<HTMLInputElement>("Sạc");
  await screen.findByText("Còn 1 món chưa bỏ vào vali");
  answers["PUT /extras/p"] = [{ status: 503, body: { detail: "Chưa lưu được" } }];
  fireEvent.click(box());
  expect(box().checked).toBe(true);
  expect(screen.getByText("Đủ đồ rồi, đi thôi!")).toBeTruthy();
  expect((await screen.findByRole("alert")).textContent).toContain("Chưa lưu được");
  await waitFor(() => expect(box().checked).toBe(false));

  answers["PUT /extras/p"] = [{ body: thing("p", "Sạc", { done: true }) }];
  fireEvent.click(box());
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  expect(box().checked).toBe(true);
  expect(sentTo("PUT /extras/p")[1].body).toEqual({ kind: "packing", title: "Sạc", group: "Đồ dùng", done: true });
});

it("can show only what is not packed yet, and keeps the keyboard's place", async () => {
  answers["GET /extras"] = [{ body: { items: [thing("p", "Sạc"), thing("q", "Kem", { done: true }), thing("r", "Áo", { group: "Quần áo", done: true })], people: 2 } }];
  render(<TripEditor original={trip()} />);
  tab("Đồ mang");
  await screen.findByText("Còn 1 món chưa bỏ vào vali");
  expect(screen.getAllByRole("checkbox")).toHaveLength(3);
  tab("Chưa xếp");
  expect(screen.getAllByRole("checkbox")).toHaveLength(1);
  expect(screen.queryByRole("heading", { name: /Quần áo/ })).toBeNull();
  answers["PUT /extras/p"] = [{ body: thing("p", "Sạc", { done: true }) }];
  fireEvent.click(screen.getByLabelText("Sạc"));
  await waitFor(() => expect(screen.queryAllByRole("checkbox")).toHaveLength(0));
  expect(document.activeElement!.textContent).toBe("Đủ đồ rồi, đi thôi!");
});

it("adds to a group, makes a new one, and brings back what was taken out", async () => {
  answers["GET /extras"] = [{ body: { items: [thing("p", "Sạc")], people: 2 } }];
  render(<TripEditor original={trip()} />);
  tab("Đồ mang");
  await screen.findByText("Còn 1 món chưa bỏ vào vali");
  answers["POST /extras"] = [{ status: 201, body: { items: [thing("r", "Tã", { group: "Cho bé" })] } }, { status: 201, body: { items: [thing("s", "Sạc")] } }];
  type("Tên nhóm mới", "Cho bé");
  fireEvent.submit(screen.getByLabelText("Tên nhóm mới"));
  await screen.findByRole("heading", { name: "Cho bé" });
  type("Thêm vào Cho bé", " Tã ");
  fireEvent.submit(screen.getByLabelText("Thêm vào Cho bé"));
  await screen.findByLabelText("Tã");
  expect(sentTo("POST /extras")[0].body).toEqual({ items: [{ kind: "packing", title: "Tã", group: "Cho bé", done: false }] });

  answers["DELETE /extras/p"] = [{ body: {} }];
  fireEvent.click(screen.getByLabelText("Bỏ Sạc"));
  fireEvent.click(await screen.findByText("Lấy lại"));
  await screen.findByLabelText("Sạc");
  expect(sentTo("POST /extras")[1].body).toEqual({ items: [{ kind: "packing", title: "Sạc", group: "Đồ dùng", done: false }] });
});

it("lets people put the real price in place of the guess", async () => {
  const saved = trip();
  const stop = (saved.itinerary.days as { activities: object[] }[])[1].activities[0];
  Object.assign(stop, { price_min: 85000, price_max: 85000, price_own: true });
  answers["POST /edit"] = [{ status: 503, body: { detail: "Chưa lưu được" } }, { body: { itinerary: saved.itinerary, version: 2, advice: null } }];
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  tab("Chi phí");
  tab("Sửa giá Bánh khọt, ~60.000đ");
  expect((screen.getByLabelText(/Mỗi người \(đ\)/) as HTMLInputElement).value).toBe("60000");
  expect(screen.getByText(/App gợi ý 50.000đ–70.000đ/)).toBeTruthy();
  type(/Mỗi người \(đ\)/, "85000");
  expect(screen.getByText(/Cả nhóm 2 người: 170.000đ/)).toBeTruthy();
  tab("Lưu");
  // A failed save keeps what was typed.
  await screen.findByText("Chưa lưu được giá, thử lại nhé.");
  tab("Lưu");
  // Without "~": it is no guess any more.
  await screen.findByRole("button", { name: "Sửa giá Bánh khọt, 85.000đ" });
  expect(sentTo("POST /edit")[1].body.op).toEqual({ type: "update", id: "b", price_min: 85000, price_max: 85000 });
});

it("puts a price on a stop that has none, or takes it away", async () => {
  answers["POST /edit"] = [{ body: { itinerary: trip().itinerary, version: 2, advice: null } }];
  render(<TripEditor original={trip()} />);
  await screen.findByRole("button", { name: /Dự kiến/ });
  tab("Chi phí");
  tab("Sửa giá Hải đăng, Chưa rõ giá");
  expect((screen.getByLabelText(/Mỗi người \(đ\)/) as HTMLInputElement).value).toBe("");
  tab("Lưu");
  await waitFor(() => expect(sentTo("POST /edit")[0]?.body.op).toEqual({ type: "update", id: "a", price_min: null, price_max: null }));
});
