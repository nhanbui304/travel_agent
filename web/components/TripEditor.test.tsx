import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { TripData } from "@/lib/trip";
import TripEditor from "./TripEditor";

vi.mock("./TripMap", () => ({ default: () => null }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

const stop = (id: string, extra = {}) => ({ id, title: `Điểm ${id}`, start_time: "08:00", ...extra });
const trip = (...days: object[][]): TripData => ({
  id: "t1",
  request: { destination: "Vũng Tàu" },
  itinerary: { days: days.map((activities, i) => ({ day_number: i + 1, activities })) as never },
});
const original = trip([stop("a"), stop("b")], [stop("c")]);

const answers: { status?: number; body: object }[] = [];
const sent: { url: string; body: { op: object; itinerary: object } }[] = [];

beforeEach(() => {
  localStorage.clear();
  Element.prototype.scrollTo = () => {}; // jsdom has none
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
    this.dispatchEvent(new Event("close"));
  };
  answers.length = sent.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method !== "POST") return new Response("{}", { status: 404 });
      sent.push({ url, body: JSON.parse(String(init.body)) });
      const answer = answers.shift()!;
      return new Response(JSON.stringify(answer.body), { status: answer.status ?? 200 });
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const reply = (next: TripData, advice: object | null = null) =>
  answers.push({ body: { itinerary: next.itinerary, advice } });

it("removes a stop, keeps the edit in this browser and undoes it", async () => {
  reply(trip([stop("b")], [stop("c")]), { verdict: "good", reasons: ["Bớt 12 phút di chuyển"], suggestion: null });
  render(<TripEditor original={original} />);
  fireEvent.click(screen.getByText("Điểm a"));
  fireEvent.click(screen.getByText("Bỏ khỏi lịch"));
  await screen.findByText("Đã bỏ Điểm a");
  expect(screen.getByText("Nên")).toBeTruthy();
  expect(screen.getByText("Bớt 12 phút di chuyển")).toBeTruthy();
  expect(screen.queryByText("Điểm a")).toBeNull();
  expect(localStorage.getItem("trip-draft:t1")).toContain("Điểm b");
  fireEvent.click(screen.getAllByText("Hoàn tác")[0]);
  expect(screen.getByText("Điểm a")).toBeTruthy();
  expect(localStorage.getItem("trip-draft:t1")).toBeNull();
});

it("opens the saved draft and can go back to the original, which can be undone", () => {
  localStorage.setItem("trip-draft:t1", JSON.stringify(trip([stop("x")])));
  render(<TripEditor original={original} />);
  expect(screen.getByText("Điểm x")).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Trang khác và tài khoản"));
  fireEvent.click(screen.getByText("Làm lại từ đầu"));
  expect(screen.getByText("Điểm a")).toBeTruthy();
  fireEvent.click(screen.getByText("Hoàn tác"));
  expect(screen.getByText("Điểm x")).toBeTruthy();
});

it("puts the stop back and says why when the server refuses", async () => {
  answers.push({ status: 422, body: { detail: "Ngày này đã đủ điểm" } });
  render(<TripEditor original={original} />);
  fireEvent.click(screen.getByText("Điểm a"));
  fireEvent.click(screen.getByLabelText("Dời Điểm a"));
  fireEvent.click(screen.getByText("Sang ngày 2"));
  expect(screen.queryByText("Điểm a")).toBeNull(); // shown moved at once
  expect((await screen.findByRole("alert")).textContent).toContain("Ngày này đã đủ điểm");
  expect(screen.getByText("Điểm a")).toBeTruthy();
  expect(localStorage.length).toBe(0);
});

it("applies a suggestion to the trip as it was before the edit, as one undo step", async () => {
  const suggestion = { day: 2, index: 0, text: "Đặt ở vị trí 1 thì hợp hơn." };
  reply(trip([stop("b")], [stop("c"), stop("a")]), { verdict: "bad", reasons: ["Thêm 30 phút di chuyển"], suggestion });
  reply(trip([stop("b")], [stop("a"), stop("c")]), { verdict: "ok", reasons: ["Thêm 2 phút di chuyển"], suggestion: null });
  render(<TripEditor original={original} />);
  fireEvent.click(screen.getByText("Điểm a"));
  fireEvent.click(screen.getByLabelText("Dời Điểm a"));
  fireEvent.click(screen.getByText("Sang ngày 2"));
  fireEvent.click(await screen.findByText("Đặt theo gợi ý"));
  await screen.findByText("Được");
  expect(sent[1].body.op).toEqual({ type: "move", id: "a", day: 2, index: 0 });
  expect(sent[1].body.itinerary).toEqual(original.itinerary);
  fireEvent.click(screen.getAllByText("Hoàn tác")[0]);
  expect(screen.getByText("Điểm a")).toBeTruthy();
  expect(screen.queryByText("Hoàn tác")).toBeNull();
});

it("sends only the changed fields and closes the form", async () => {
  reply(trip([stop("a", { note: "Mang áo" }), stop("b")], [stop("c")]));
  render(<TripEditor original={original} />);
  fireEvent.click(screen.getByText("Điểm a"));
  fireEvent.click(screen.getByText("Sửa"));
  fireEvent.change(screen.getByLabelText("Ghi chú"), { target: { value: "Mang áo" } });
  fireEvent.click(screen.getByText("Lưu"));
  await screen.findByText("Đã sửa Điểm a");
  expect(sent[0].body.op).toEqual({ type: "update", id: "a", note: "Mang áo" });
  expect(screen.getByText("Mang áo")).toBeTruthy();
  await waitFor(() => expect(screen.queryByText("Lưu")).toBeNull());
});

it("adds a stop of the traveller's own at the end of the day", async () => {
  reply(trip([stop("a"), stop("b"), stop("n", { title: "Nhà bạn" })], [stop("c")]));
  render(<TripEditor original={original} />);
  fireEvent.click(screen.getByText("Thêm điểm"));
  fireEvent.click(screen.getByText("Tự nhập điểm khác"));
  fireEvent.change(screen.getByLabelText("Tên điểm"), { target: { value: "Nhà bạn" } });
  fireEvent.click(screen.getByText("Thêm vào ngày 1"));
  await screen.findByText("Đã thêm Nhà bạn vào ngày 1");
  expect(sent[0].body.op).toEqual({ type: "add", day: 1, index: 2, title: "Nhà bạn" });
});

it("opens one stop at a time", () => {
  render(<TripEditor original={original} />);
  fireEvent.click(screen.getByText("Điểm a"));
  fireEvent.click(screen.getByText("Điểm b"));
  expect(screen.getAllByText("Bỏ khỏi lịch")).toHaveLength(1);
  fireEvent.click(screen.getByText("Điểm b"));
  expect(screen.queryByText("Bỏ khỏi lịch")).toBeNull();
});

const places = [
  { name: "Tháp Tam Thắng", place_id: "p1", lat: 1, lon: 2, rating: 4.7, category: "sight" },
  { name: "Điểm a", place_id: "p2" },
  { name: "Quán Cũ", lat: 3, lon: 4 },
];
const withPlaces: TripData = { ...original, itinerary: { ...original.itinerary, options: places } };

it("offers the places that are not in the plan yet, in a list that can be hidden", () => {
  render(<TripEditor original={withPlaces} />);
  expect(screen.queryByText("Tháp Tam Thắng")).toBeNull();
  fireEvent.click(screen.getByText("Địa điểm khác (2)"));
  expect(screen.getByRole("complementary", { name: "Địa điểm khác có thể ghé" })).toBeTruthy();
  expect(screen.getByLabelText("Thêm Tháp Tam Thắng")).toBeTruthy();
  expect(screen.queryByLabelText("Thêm Điểm a")).toBeNull();
  // The assistant takes the same side.
  fireEvent.click(screen.getByText("Hỏi trợ lý"));
  expect(screen.queryByText("Tháp Tam Thắng")).toBeNull();
  fireEvent.click(screen.getByText("Địa điểm khác (2)"));
  fireEvent.click(screen.getByLabelText("Ẩn địa điểm khác"));
  expect(screen.queryByText("Tháp Tam Thắng")).toBeNull();
});

it("asks how a place goes in: arranged by the app, or last in the day", async () => {
  render(<TripEditor original={withPlaces} />);
  fireEvent.click(screen.getByText("Địa điểm khác (2)"));
  const added = (extra: object) => ({ ...trip([stop("a"), stop("b")], [stop("c"), stop("n", extra)]), itinerary: { ...trip([stop("a"), stop("b")], [stop("c"), stop("n", extra)]).itinerary, options: places } });

  reply(added({ title: "Tháp Tam Thắng", place_id: "p1" }));
  fireEvent.click(screen.getByLabelText("Thêm Tháp Tam Thắng"));
  expect(screen.getByLabelText<HTMLSelectElement>("Vào ngày").value).toBe("1");
  fireEvent.change(screen.getByLabelText("Vào ngày"), { target: { value: "2" } });
  fireEvent.click(screen.getByText("Tự sắp cho hợp"));
  await screen.findByText("Đã thêm Tháp Tam Thắng vào ngày 2");
  expect(sent[0].body.op).toEqual({ type: "add", day: 2, place_id: "p1" });
  // It shows that day, and the place is no longer offered.
  expect(screen.getByText("Điểm c")).toBeTruthy();
  expect(screen.queryByLabelText("Thêm Tháp Tam Thắng")).toBeNull();

  reply(added({}));
  fireEvent.click(screen.getByLabelText("Thêm Quán Cũ"));
  fireEvent.click(screen.getByText("Để cuối ngày, tôi tự kéo"));
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[1].body.op).toEqual({ type: "add", day: 2, index: 2, title: "Quán Cũ", lat: 3, lon: 4 });
});

it("adds nothing when the question is closed", () => {
  render(<TripEditor original={withPlaces} />);
  fireEvent.click(screen.getByText("Địa điểm khác (2)"));
  fireEvent.click(screen.getByLabelText("Thêm Quán Cũ"));
  fireEvent.click(screen.getByText("Hủy"));
  expect(screen.queryByText("Tự sắp cho hợp")).toBeNull();
  expect(sent).toHaveLength(0);
});
