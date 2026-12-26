import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { parseTrip } from "@/lib/trip";
import DayList from "./DayList";

afterEach(cleanup);

const trip = parseTrip({
  id: "t1",
  request: { destination: "Vũng Tàu" },
  itinerary: {
    days: [
      {
        day_number: 1,
        activities: [{ title: "Bãi Sau" }, { title: "Hải đăng", start_time: "09:30" }],
        legs: [[12, 3.4]],
        warnings: ["Lịch hơi sát giờ"],
      },
      { day_number: 2, activities: [{ title: "Hồ Mây" }] },
    ],
  },
});

const show = (selected: number | "all", onToggle = () => {}) =>
  render(
    <DayList
      trip={trip}
      selected={selected}
      activeKey={null}
      busy={false}
      readOnly={false}
      onToggle={onToggle}
      renderPanel={() => null}
      renderEnd={() => null}
    />,
  );

it("shows an activity that only has a title", () => {
  const { container } = show(1);
  expect(screen.getByText("Bãi Sau")).toBeTruthy();
  expect(container.textContent).not.toMatch(/undefined|null|NaN/);
});

it("shows travel between stops, warnings and only the chosen day", () => {
  show(1);
  expect(screen.getByText("3,4 km").parentElement!.textContent).toBe("3,4 km, 12 phút");
  expect(screen.getByText("Lịch hơi sát giờ")).toBeTruthy();
  expect(screen.queryByText("Hồ Mây")).toBeNull();
});

it("shows every day for the overview and reports the clicked stop", () => {
  const onToggle = vi.fn();
  show("all", onToggle);
  fireEvent.click(screen.getByText("Hồ Mây"));
  expect(onToggle).toHaveBeenCalledWith("2-0");
});

it("calls a stop by its place, keeps the plan's own words and divides the day", () => {
  const { container } = render(
    <DayList
      trip={parseTrip({
        id: "t2",
        request: { destination: "Vũng Tàu" },
        itinerary: {
          days: [
            {
              day_number: 1,
              activities: [
                { id: "a", title: "Khám phá kiến trúc tại Bạch Dinh", location: "Bạch Dinh", start_time: "09:00", lat: 1, lon: 1 },
                { id: "b", title: "Cà phê với Lan", location: "Soho", start_time: "10:00" },
                { id: "c", title: "Tắm biển", location: "Vũng Tàu" },
                { id: "d", title: "Ăn trưa", start_time: "12:00", is_meal: true },
              ],
              legs: [[5, 3.9], null, null],
            },
          ],
        },
      })}
      selected={1}
      activeKey="a"
      busy={false}
      readOnly
      onToggle={() => {}}
      renderPanel={() => null}
      renderEnd={() => null}
    />,
  );
  expect(screen.getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent)).toEqual([
    "Bạch Dinh", "Soho", "Tắm biển", "Ăn trưa",
  ]);
  // Open, it shows the whole sentence; closed, only one that says something else than the name.
  expect(screen.getByText("Khám phá kiến trúc tại Bạch Dinh")).toBeTruthy();
  expect(screen.getByText("Cà phê với Lan")).toBeTruthy();
  expect([...container.querySelectorAll(".day-part")].map((part) => part.textContent)).toEqual(["Sáng", "Trưa"]);
  expect(screen.getByText("Bữa trưa")).toBeTruthy();
  expect(screen.getByText("4 điểm, hơn 3,9 km")).toBeTruthy();
  expect(screen.getAllByText("Chưa tính được đường đi")).toHaveLength(2);
  expect(screen.getAllByText("Chưa có vị trí trên bản đồ")).toHaveLength(3);
});

it("moves a stop from its menu, with the keyboard too", () => {
  const onMove = vi.fn();
  render(
    <DayList
      trip={trip}
      selected={1}
      activeKey={null}
      busy={false}
      readOnly={false}
      onToggle={() => {}}
      onMove={onMove}
      renderPanel={() => null}
      renderEnd={() => null}
    />,
  );
  const button = screen.getByLabelText("Dời Hải đăng");
  fireEvent.click(button);
  expect(screen.getByRole<HTMLButtonElement>("menuitem", { name: "Dời xuống" }).disabled).toBe(true);
  expect(document.activeElement?.textContent).toBe("Dời lên");
  fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
  expect(document.activeElement?.textContent).toBe("Sang ngày 2");
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  expect(screen.queryByRole("menu")).toBeNull();
  expect(document.activeElement).toBe(button);
  fireEvent.click(button);
  fireEvent.click(screen.getByText("Dời lên"));
  fireEvent.click(button);
  fireEvent.click(screen.getByText("Sang ngày 2"));
  expect(onMove.mock.calls.map(([op]) => op)).toEqual([
    { type: "move", id: "1-1", day: 1, index: 0 },
    { type: "move", id: "1-1", day: 2, index: 1 },
  ]);
});

it("shows local prices and how to get around on a trip abroad", () => {
  const abroad = parseTrip({
    id: "t2",
    request: { destination: "Singapore", transport: "transit", currency: "SGD", rate: 20000, rate_date: "2026-12-22" },
    itinerary: {
      days: [
        {
          day_number: 1,
          activities: [
            { title: "Merlion", lat: 1.287, lon: 103.854, price_min: 5, price_max: 8 },
            { title: "Chinatown", lat: 1.284, lon: 103.844 },
            { title: "Sân bay Changi", lat: 1.364, lon: 103.991 },
          ],
          legs: [[13, 1], [48, 18]],
        },
      ],
    },
  });
  render(
    <DayList trip={abroad} selected={1} activeKey={null} busy={false} readOnly onToggle={() => {}} renderPanel={() => null} renderEnd={() => null} />,
  );
  expect(screen.getByText("5–8 SGD")).toBeTruthy();
  expect(screen.getByText("khoảng 100.000–160.000đ")).toBeTruthy();
  expect(screen.getByText(/Đi bộ, khoảng 13 phút/)).toBeTruthy();
  expect(screen.getByText(/Metro, xe buýt, khoảng 48 phút/)).toBeTruthy();
  const link = screen.getByRole("link", { name: "Chỉ đường tới Sân bay Changi" }) as HTMLAnchorElement;
  expect(new URL(link.href).searchParams.get("travelmode")).toBe("transit");
  expect(screen.getByText(/tỷ giá ngày 22\/12\/2026/)).toBeTruthy();
});

it("adds none of that to a trip at home", () => {
  show("all");
  expect(screen.queryByText(/tỷ giá/)).toBeNull();
});


it("says that a price is not known instead of leaving it out", () => {
  const row = (activity: object) => {
    cleanup();
    return render(
      <DayList
        trip={parseTrip({ id: "t", request: { destination: "Phú Yên" }, itinerary: { days: [{ day_number: 1, activities: [activity] }] } })}
        selected={1}
        activeKey={null}
        busy={false}
        readOnly
        onToggle={() => {}}
        renderPanel={() => null}
        renderEnd={() => null}
      />,
    ).container.textContent;
  };
  expect(row({ title: "Bảo tàng Phú Yên", category: "sight" })).toContain("Chưa rõ giá");
  expect(row({ title: "Quảng trường", category: "sight", price_min: 0, price_max: 0 })).toContain("Miễn phí");
  expect(row({ title: "Bánh canh", category: "food", price_min: 35000, price_max: 50000 })).toContain("ước tính");
  // Written by hand, it may be no place at all.
  expect(row({ title: "Ngủ trưa" })).not.toContain("Chưa rõ giá");
});

it("shows the way between stops by motorbike, from the phone on the day itself", () => {
  const home = parseTrip({
    id: "t3",
    request: { destination: "Đà Lạt", transport: "motorbike" },
    itinerary: { days: [1, 2].map((day_number) => ({ day_number, activities: [{ title: "Ga", lat: 11.94, lon: 108.45 }, { title: `Hồ ${day_number}`, lat: 11.95, lon: 108.44 }], legs: [[6, 2]] })) },
  });
  render(<DayList trip={home} selected="all" activeKey={null} busy={false} today={2} readOnly onToggle={() => {}} renderPanel={() => null} renderEnd={() => null} />);
  const way = (name: string) => new URL((screen.getByRole("link", { name: `Chỉ đường tới ${name}` }) as HTMLAnchorElement).href).searchParams;
  expect(way("Hồ 1").get("travelmode")).toBe("two-wheeler");
  expect(way("Hồ 1").get("origin")).toBe("11.94,108.45");
  expect(way("Hồ 2").get("origin")).toBeNull();
});
