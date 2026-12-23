import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { byCity, forgetFavourites, type SavedPlace } from "@/lib/favourites";
import { kindOf, spotsOf } from "@/lib/spots";
import { parseTrip, type TripData } from "@/lib/trip";
import Favourites from "./Favourites";
import type { Nearby } from "@/lib/nearby";
import TripEditor from "./TripEditor";

const map = vi.hoisted(() => ({ props: {} as { sides: { key: string; icon: string }[]; filtered: Set<string>; onSide: (key: string) => void; near: string[]; onNear: (found: Nearby) => void; look: { key: string } | null } }));
const session = vi.hoisted(() => ({ me: { id: "u1", email: "me@x.com", name: "Minh" } as object | null, signIn: vi.fn(async () => true) }));
vi.mock("./TripMap", () => ({
  default: (props: typeof map.props) => {
    map.props = props;
    return null;
  },
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/useTripLive", () => ({ useTripLive: () => [] }));
vi.mock("@/lib/supabase/session", () => ({ authHeaders: async () => ({}), currentUser: async () => session.me, signIn: session.signIn }));

const place = (id: string, more: Partial<SavedPlace> = {}): SavedPlace => ({ place_id: id, name: `Chỗ ${id}`, category: "sight", city: "da lat", lat: 11.9, lon: 108.4, ...more });
const TRIP: TripData = {
  id: "t1",
  version: 1,
  access: { role: "owner", sign_in_to_edit: false },
  request: { destination: "Đà Lạt" },
  itinerary: {
    days: [
      {
        day_number: 1,
        activities: [
          { id: "a", title: "Hồ", category: "sight", place_id: "ho", lat: 1, lon: 1 },
          { id: "b", title: "Phở", is_meal: true, lat: 1, lon: 1 },
        ],
      },
    ],
    options: [{ name: "Quán Cây", place_id: "cay", category: "cafe", lat: 11.94, lon: 108.45 }],
  },
};

let answers: Record<string, { status?: number; body: object }>;
let calls: string[];
beforeEach(() => {
  HTMLDialogElement.prototype.showModal = vi.fn();
  forgetFavourites();
  session.me = { id: "u1", email: "me@x.com", name: "Minh" };
  session.signIn.mockClear();
  localStorage.clear();
  calls = [];
  answers = {
    "GET /extras": { body: { items: [], people: 2 } },
    "GET /api/favourites": { body: { places: [place("da"), place("hue", { city: "hue" })] } },
    "GET /api/loved": { body: { places: [place("ho"), place("cay", { category: "cafe" }), place("nui", { loved: 4 })] } },
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const call = `${init?.method ?? "GET"} ${url.replace("/api/trips/t1", "").replace(/\?.*/, "")}`;
    calls.push(call);
    const answer = answers[call] ?? { status: 404, body: {} };
    return new Response(JSON.stringify(answer.body), { status: answer.status ?? 200 });
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("knows the kind of every stop", () => {
  expect([{ category: "cafe", is_meal: true }, { is_meal: true }, { category: "bar" }, {}].map(kindOf)).toEqual(["cafe", "food", "sight", "sight"]);
});

it("lists each other place once, without those in the plan", () => {
  const trip = parseTrip(TRIP);
  const spots = spotsOf(trip, [place("cay"), place("hue", { city: "hue" })], [place("ho"), place("cay"), place("nui")]);
  expect(spots.map(({ place_id, from }) => [place_id, from])).toEqual([["cay", "saved"], ["nui", "loved"]]);
});

it("groups saved places by city", () => {
  expect(byCity([place("1"), place("2", { city: "hue" }), place("3")]).map(([city, places]) => [city, places.length])).toEqual([["Đà Lạt", 2], ["Huế", 1]]);
});

it("shows only one kind, on the map and on the right", async () => {
  render(<TripEditor original={TRIP} />);
  // Saved here, with the trip, loved by others.
  await screen.findByText("Địa điểm khác (3)");
  expect(map.props.sides).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Cà phê" }));
  expect([...map.props.filtered]).toEqual(["a", "b"]);
  expect(map.props.sides.map(({ key, icon }) => [key, icon])).toEqual([["spot:cay", "cafe"]]);
  expect(screen.getByText("Địa điểm khác (1)")).toBeTruthy();

  act(() => map.props.onSide("spot:cay"));
  const list = screen.getByRole("complementary");
  expect(within(list).getByText("Quán Cây").closest(".option")!.className).toContain("is-open");
  expect(within(list).queryByText("Chỗ nui")).toBeNull();

  fireEvent.click(within(list).getByRole("button", { name: "Cà phê" }));
  expect(map.props.filtered.size).toBe(0);
  expect(within(list).getByText("Bạn đã lưu ở Đà Lạt")).toBeTruthy();
  expect(within(list).getByText("Được yêu thích ở đây")).toBeTruthy();
  expect(within(list).getByText("4 người yêu thích")).toBeTruthy();
});

it("adds the place that was meant, whichever part of the list it is in", async () => {
  render(<TripEditor original={TRIP} />);
  fireEvent.click(await screen.findByText("Địa điểm khác (3)"));
  fireEvent.click(screen.getByLabelText("Thêm Chỗ nui"));
  expect(screen.getByRole("dialog", { hidden: true }).textContent).toContain("Chỗ nui");
});

it("saves with the heart, and takes it back when that fails", async () => {
  render(<TripEditor original={TRIP} />);
  fireEvent.click(await screen.findByText("Địa điểm khác (3)"));
  const heart = () => screen.getByRole("button", { name: /Chỗ nui/, pressed: undefined, expanded: undefined, description: /thích|được/ });
  answers["PUT /api/favourites/nui"] = { status: 503, body: {} };
  fireEvent.click(heart());
  await waitFor(() => expect(heart().getAttribute("aria-label")).toContain("Chưa lưu được"));
  expect(heart().getAttribute("aria-pressed")).toBe("false");
  answers["PUT /api/favourites/nui"] = { body: place("nui") };
  fireEvent.click(heart());
  await waitFor(() => expect(calls.filter((call) => call.startsWith("PUT"))).toHaveLength(2));
  await waitFor(() => expect(heart().getAttribute("aria-pressed")).toBe("true"));
});

it("asks people who are signed out to sign in first", async () => {
  session.me = null;
  render(<TripEditor original={TRIP} />);
  fireEvent.click(screen.getByText("Hồ", { selector: ".stop-name" }));
  fireEvent.click(await screen.findByText("Đăng nhập để lưu chỗ này"));
  expect(session.signIn).toHaveBeenCalled();
  expect(calls).not.toContain("GET /api/favourites");
});

it("asks for an account on the page of the saved places", async () => {
  session.me = null;
  render(<Favourites />);
  expect(await screen.findByRole("heading", { level: 1, name: "Địa điểm yêu thích" })).toBeTruthy();
  expect(screen.getByText("Đăng nhập")).toBeTruthy();
});

it("keeps the saved places by city on a page of their own", async () => {
  render(<Favourites />);
  expect(await screen.findByRole("heading", { level: 1, name: "Địa điểm yêu thích" })).toBeTruthy();
  expect(await screen.findByRole("heading", { name: "Đà Lạt" })).toBeTruthy();
  answers["DELETE /api/favourites/hue"] = { body: {} };
  fireEvent.click(screen.getByLabelText("Yêu thích Chỗ hue"));
  await waitFor(() => expect(screen.queryByRole("heading", { name: "Huế" })).toBeNull());
});

it("says so when the saved places could not be loaded", async () => {
  answers["GET /api/favourites"] = { status: 503, body: {} };
  render(<Favourites />);
  fireEvent.click(await screen.findByText("Thử lại"));
  await waitFor(() => expect(calls.filter((call) => call === "GET /api/favourites")).toHaveLength(2));
});

const wide = (width: number) => {
  window.innerWidth = width;
  fireEvent(window, new Event("resize"));
};

it("has the list open at once where there is room, without a sign for each place on the map", async () => {
  wide(1440);
  try {
    render(<TripEditor original={TRIP} />);
    const list = await screen.findByRole("complementary");
    await within(list).findByText("Chỗ nui");
    expect(map.props.sides).toEqual([]);
    // Opening one shows where it is, and closing it takes the sign away.
    fireEvent.click(within(list).getByText("Chỗ nui"));
    expect(map.props.sides.map(({ key }) => key)).toEqual(["spot:nui"]);
    expect(map.props.look?.key).toBe("spot:nui");
    expect(calls).toContain("GET /api/places/nui");
    fireEvent.click(within(list).getByText("Chỗ nui"));
    expect(map.props.sides).toEqual([]);
    // Closed by hand it stays closed.
    fireEvent.click(screen.getByLabelText("Ẩn địa điểm khác"));
    expect(screen.queryByRole("complementary")).toBeNull();
    fireEvent.click(screen.getByText("Hỏi trợ lý"));
    expect(screen.queryByRole("complementary")).toBeNull();
  } finally {
    wide(1024);
  }
});

it("finds shops around on the map and keeps the stops of the day", async () => {
  render(<TripEditor original={TRIP} />);
  await screen.findByText("Địa điểm khác (3)");
  fireEvent.click(screen.getByRole("button", { name: "Siêu thị, chợ" }));
  expect(map.props.near).toEqual(["market"]);
  expect(map.props.filtered.size).toBe(0);
  const shop = { name: "Chợ Đà Lạt", lat: 11.94, lon: 108.44, category: "market", from: "near" as const, key: "k", what: "Chợ" };
  act(() => map.props.onNear({ spots: [shop], center: { lat: 11.94, lon: 108.44 } }));
  expect(map.props.sides.map(({ key, icon }) => [key, icon])).toEqual([["spot:k", "market"]]);
  act(() => map.props.onSide("spot:k"));
  const list = screen.getByRole("complementary");
  expect(within(list).getByText("Xem ảnh, đánh giá trên Google Maps").getAttribute("href")).toContain("@11.940000,108.440000");
  // The map was moved on: what is looked at stays, and there is a way to go on searching.
  act(() => map.props.onNear({ spots: [], center: { lat: 11.9, lon: 108.4 } }));
  expect(within(list).getByText("Chợ Đà Lạt")).toBeTruthy();
  fireEvent.click(within(list).getByText("Chợ Đà Lạt"));
  expect(within(list).getByText(/Bản đồ chưa ghi chỗ nào/)).toBeTruthy();
  expect(within(list).getByText("Tìm siêu thị, chợ trên Google Maps")).toBeTruthy();
});
