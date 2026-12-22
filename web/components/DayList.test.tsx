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
  expect(screen.getByText("12 phút, 3,4 km")).toBeTruthy();
  expect(screen.getByText("Lịch hơi sát giờ")).toBeTruthy();
  expect(screen.queryByText("Hồ Mây")).toBeNull();
});

it("shows every day for the overview and reports the clicked stop", () => {
  const onToggle = vi.fn();
  show("all", onToggle);
  fireEvent.click(screen.getByText("Hồ Mây"));
  expect(onToggle).toHaveBeenCalledWith("2-0");
});
