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
