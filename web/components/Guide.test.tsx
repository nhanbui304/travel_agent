import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { TripData } from "@/lib/trip";
import { GUIDE_LINK } from "@/lib/guide";
import Home from "./Home";
import TripEditor from "./TripEditor";

vi.mock("./TripMap", () => ({ default: () => <div className="map-view" /> }));
vi.mock("./CountryMap", () => ({ default: () => null }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/useTripLive", () => ({ useTripLive: () => [] }));
vi.mock("@/lib/supabase/session", () => ({ authHeaders: async () => ({}), currentUser: async () => null, signIn: vi.fn() }));

const trip = (role?: "owner" | "view"): TripData => ({
  id: "t1",
  version: 1,
  ...(role && { access: { role, sign_in_to_edit: false } }),
  request: { destination: "Vũng Tàu" },
  itinerary: {
    days: [
      { day_number: 1, activities: [{ id: "a", title: "Hải đăng" }] },
      { day_number: 2, activities: [{ id: "b", title: "Bãi Sau" }] },
    ],
    options: [{ name: "Hồ Mây" }],
  },
});

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, "", "/demo");
  Element.prototype.scrollTo = () => {};
  Element.prototype.scrollIntoView = () => {};
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
    this.dispatchEvent(new Event("close"));
  };
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 404 })));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
/** Presses "Tiếp" until the end and returns the headings on the way. */
const drive = () => {
  press("Đi thôi");
  const signs: string[] = [];
  while (screen.queryByRole("button", { name: "Tiếp" })) {
    signs.push(document.querySelector(".guide h2")!.textContent!);
    press("Tiếp");
  }
  return signs;
};

it("shows a new visitor around once", () => {
  const first = render(<TripEditor original={trip()} welcome />);
  const signs = drive();
  expect(signs).toHaveLength(8);
  expect(new Set(signs).size).toBe(8);
  expect(screen.getByText("Tới nơi rồi")).toBeTruthy();
  press("Xem tiếp chuyến mẫu");
  expect(document.querySelector(".guide")).toBeNull();
  first.unmount();
  render(<TripEditor original={trip()} welcome />);
  expect(document.querySelector(".guide")).toBeNull();
});

it("can be left at any time and does not come back by itself", () => {
  const first = render(<TripEditor original={trip()} welcome />);
  press("Để sau");
  expect(document.querySelector(".guide")).toBeNull();
  first.unmount();
  render(<TripEditor original={trip()} welcome />);
  expect(document.querySelector(".guide")).toBeNull();
});

it("goes back one stop", () => {
  render(<TripEditor original={trip()} welcome />);
  press("Đi thôi");
  const first = document.querySelector(".guide h2")!.textContent;
  press("Tiếp");
  press("Quay lại");
  expect(document.querySelector(".guide h2")!.textContent).toBe(first);
});

it("starts again from the button and from the link on the home page", async () => {
  localStorage.setItem("guide-seen", "1");
  const menu = render(<TripEditor original={trip("owner")} welcome />);
  press("Trang khác và tài khoản");
  fireEvent.click(screen.getByRole("button", { name: "Hướng dẫn" }));
  expect(screen.getByRole("button", { name: "Đi thôi" })).toBeTruthy();
  menu.unmount();

  window.history.replaceState(null, "", GUIDE_LINK);
  const link = render(<TripEditor original={trip()} welcome />);
  press("Để sau");
  expect(window.location.search).toBe("");
  link.unmount();

  await act(async () => void render(<Home today="2027-01-05" />));
  expect(screen.getByRole("link", { name: /một vòng/ }).getAttribute("href")).toBe(GUIDE_LINK);
});

it("leaves out what somebody who only looks cannot do", () => {
  render(<TripEditor original={trip("view")} welcome />);
  // Not by itself: they came for the trip of a friend.
  expect(document.querySelector(".guide")).toBeNull();
  press("Trang khác và tài khoản");
  fireEvent.click(screen.getByRole("button", { name: "Hướng dẫn" }));
  expect(drive()).toHaveLength(4);
});

it("shows the whole trip on the map, and one day everywhere else", async () => {
  render(<TripEditor original={trip()} welcome />);
  press("Đi thôi");
  const chosen = () => document.querySelector(".day-tabs [aria-pressed=true]")!.textContent;
  expect(chosen()).toBe("Ngày 1");
  for (let n = 0; n < 4; n++) press("Tiếp");
  await waitFor(() => expect(chosen()).toBe("Cả chuyến"));
  press("Tiếp");
  await waitFor(() => expect(chosen()).toBe("Ngày 1"));
});
