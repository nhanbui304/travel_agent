// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { parkingPath } from "@/lib/parking";
import Parking from "./Parking";
import PlaceDetails from "./PlaceDetails";

vi.mock("@/lib/supabase/session", () => ({ authHeaders: async () => ({ Authorization: "Bearer x" }) }));

const PARK = { name: "", lat: 10.8, lon: 106.7, metres: 150, minutes: 3, covered: false, fee: true };
const answers: Record<string, { status?: number; body?: object }> = {};

beforeEach(() => {
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const { status = 200, body = {} } = answers[`${init?.method ?? "GET"} ${url}`] ?? { status: 404 };
    return new Response(JSON.stringify(body), { status });
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows the nearest car park at once and asks about the place itself only on a click", async () => {
  answers["GET /api/places/a/parking"] = { body: { car_parks: [PARK], answer: null, can_ask: true, at: null } };
  const remark = { source: "web", quote: "Có sân đậu ô tô", by: "Blog", when: "", url: "javascript:alert(1)" };
  answers["POST /api/places/a/parking"] = { body: { answer: { level: "maybe", google_lot: true, google_link: "", remarks: [remark] } } };
  render(<Parking path="/api/places/a/parking" />);
  expect((await screen.findByText(/cách khoảng 150 m, đi bộ 3 phút, có thu phí/)).querySelector("a")?.href).toContain("10.8,106.7");
  fireEvent.click(screen.getByText("Xem quán có chỗ đậu xe hơi không"));
  expect(await screen.findByText("Có thể có chỗ đậu xe hơi, nên gọi quán hỏi trước")).toBeTruthy();
  expect(screen.getByText("“Có sân đậu ô tô”")).toBeTruthy();
  expect(screen.getByText("Blog, bài viết").closest("a")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});

it("can be tried again after a failure, and offers nothing on the sample trip", async () => {
  answers["GET /api/places/b/parking"] = { body: { car_parks: [], answer: null, can_ask: true, at: null } };
  answers["POST /api/places/b/parking"] = { status: 503 };
  const { unmount } = render(<Parking path="/api/places/b/parking" />);
  fireEvent.click(await screen.findByText("Xem quán có chỗ đậu xe hơi không"));
  expect((await screen.findByRole("alert")).textContent).toContain("thử lại sau");
  expect(screen.getByRole<HTMLButtonElement>("button").disabled).toBe(false);
  unmount();
  const { container } = render(<Parking path="/api/places/b/parking" savedOnly />);
  expect(container.innerHTML).toBe("");
});

it("goes by name and position for a place without an id", async () => {
  const path = "/api/parking?name=Qu%C3%A1n+T%C6%B0&city=TP+HCM&lat=10.8&lon=106.7";
  answers[`GET ${path}`] = { body: { car_parks: [PARK], answer: null, can_ask: true, at: null } };
  const stop = { id: "s", title: "Ăn trưa", location: "Quán Tư", lat: 10.8, lon: 106.7 };
  render(<PlaceDetails activity={stop} city="TP HCM" />);
  expect(await screen.findByText(/cách khoảng 150 m/)).toBeTruthy();
  expect(parkingPath({ name: "Quán Tư", city: "TP HCM" })).toBeNull();
});

it("leads on to Google Maps when nobody says anything about parking", async () => {
  const answer = { level: "unknown", google_lot: false, google_link: "", remarks: [] };
  answers["GET /api/places/c/parking"] = { body: { car_parks: [], answer, can_ask: false, at: { lat: 13.09, lon: 109.31 } } };
  render(<Parking path="/api/places/c/parking" />);
  expect(await screen.findByText(/Chưa thấy ai nhắc tới/)).toBeTruthy();
  const link = screen.getByText("Tìm bãi đỗ xe ô tô quanh đây trên Google Maps").closest("a")!.href;
  expect(decodeURIComponent(link)).toContain("/maps/search/bãi đỗ xe ô tô/@13.090000,109.310000,16z");
});
