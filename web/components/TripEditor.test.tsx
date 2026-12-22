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
