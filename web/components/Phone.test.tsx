import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { TripData } from "@/lib/trip";
import { AWAY, FULL, HALF, stopAfter } from "@/lib/useSheet";
import TripEditor from "./TripEditor";

const map = vi.hoisted(() => ({ props: {} as { filtered: Set<string>; covered: () => number } }));
vi.mock("./TripMap", () => ({
  default: (props: typeof map.props) => {
    map.props = props;
    return null;
  },
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

const TRIP: TripData = {
  id: "t1",
  request: { destination: "Vũng Tàu" },
  itinerary: {
    days: [
      {
        day_number: 1,
        activities: [
          { id: "a", title: "Bãi Trước", category: "sight", start_time: "08:00" },
          { id: "b", title: "Bánh khọt", is_meal: true, start_time: "12:00" },
        ],
      },
    ] as never,
    options: [{ name: "Hải đăng", category: "sight" }],
  },
};

beforeEach(() => {
  localStorage.clear();
  Element.prototype.scrollTo = () => {};
  vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("innerHeight", 800);
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 404 })));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const height = () => screen.getByRole("main").dataset.sheet;

it("goes to the nearest stop, or to the next one when it is flicked", () => {
  const all = [0, 340, 700];
  expect([10, 200, 400, 600].map((y) => stopAfter(all, y, 0))).toEqual([FULL, HALF, HALF, AWAY]);
  expect(stopAfter(all, 360, 1)).toBe(AWAY);
  expect(stopAfter(all, 320, -1)).toBe(FULL);
  // Past the last one there is nowhere to go.
  expect(stopAfter(all, 700, 1)).toBe(AWAY);
  expect(stopAfter(all, 0, -1)).toBe(FULL);
});

it("covers the map, half of it or none of it", () => {
  render(<TripEditor original={TRIP} />);
  expect(height()).toBe(`${HALF}`);
  fireEvent.click(screen.getByLabelText("Mở rộng lịch"));
  expect(height()).toBe(`${FULL}`);
  expect(screen.getByLabelText<HTMLButtonElement>("Mở rộng lịch").disabled).toBe(true);
  fireEvent.click(screen.getByLabelText("Thu nhỏ lịch"));
  fireEvent.click(screen.getByLabelText("Thu nhỏ lịch"));
  expect(height()).toBe(`${AWAY}`);
  expect(map.props.covered()).toBeLessThan(100);
  fireEvent.click(screen.getByText("Vũng Tàu"));
  expect(height()).toBe(`${HALF}`);
});

it("has one button for all kinds of places", () => {
  render(<TripEditor original={TRIP} />);
  expect(screen.queryByRole("group", { name: "Chỉ hiện" })).toBeNull();
  const button = screen.getByRole("button", { name: "Địa điểm" });
  const list = within(screen.getByText("Hiện trên bản đồ").closest<HTMLElement>(".kind-list")!);
  fireEvent.click(list.getByLabelText("Quán ăn"));
  expect(button.textContent).toBe("Quán ăn");
  // The stops that are not food.
  expect([...map.props.filtered]).toEqual(["a"]);
  fireEvent.click(list.getByLabelText("Tham quan"));
  expect(button.textContent).toBe("2 loại");
  fireEvent.click(list.getByText("Bỏ chọn"));
  expect(button.textContent).toBe("Địa điểm");
  fireEvent.click(list.getByText("Gợi ý khác (1)"));
  expect(screen.getByRole("complementary", { name: "Địa điểm khác có thể ghé" })).toBeTruthy();
});

it("keeps what is seldom used in the menu", () => {
  render(<TripEditor original={TRIP} />);
  fireEvent.click(screen.getByLabelText("Trang khác và tài khoản"));
  const names = within(screen.getByRole("menu")).getAllByRole("menuitem").map((item) => item.textContent);
  expect(names).toEqual(expect.arrayContaining(["Tải lịch", "Giao diện và cỡ chữ", "Bật tiếng", "Hướng dẫn"]));
});

it("installs the app, or says how where the browser leaves that to the person", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: !query.includes("standalone") }));
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  const prompt = vi.fn(async () => {});
  window.installOffer = Object.assign(new Event("beforeinstallprompt"), { prompt });
  render(<TripEditor original={TRIP} />);
  const press = () => {
    fireEvent.click(screen.getByLabelText("Trang khác và tài khoản"));
    fireEvent.click(screen.getByText("Cài app vào điện thoại"));
  };
  press();
  await vi.waitFor(() => expect(prompt).toHaveBeenCalledOnce());
  expect(screen.queryByText("Đưa app ra màn hình chính")).toBeNull();
  press();
  expect(await screen.findByText("Đưa app ra màn hình chính")).toBeTruthy();
});
