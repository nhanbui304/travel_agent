import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useWidths } from "@/lib/useWidths";
import { parseTrip } from "@/lib/trip";
import PanelEdge from "./PanelEdge";
import WeatherPanel from "./WeatherPanel";

beforeEach(() => {
  localStorage.clear();
  HTMLElement.prototype.setPointerCapture = vi.fn();
});
afterEach(cleanup);

function Edge() {
  const [widths, setWidth] = useWidths();
  return (
    <main className="trip">
      <PanelEdge side="left" of="lịch" width={widths.left} onWidth={(width) => setWidth("left", width)} />
    </main>
  );
}
const edge = () => screen.getByRole("separator", { name: "Chỉnh độ rộng lịch" });
const now = () => Number(edge().getAttribute("aria-valuenow"));

it("makes a panel wider by dragging, within limits, and remembers it", () => {
  render(<Edge />);
  const before = now();
  fireEvent.pointerDown(edge(), { clientX: 400, button: 0 });
  fireEvent.pointerMove(edge(), { clientX: 460 });
  expect(document.querySelector<HTMLElement>(".trip")!.style.getPropertyValue("--side-w")).toBe(`${before + 60}px`);
  fireEvent.lostPointerCapture(edge());
  expect(now()).toBe(before + 60);
  fireEvent.pointerDown(edge(), { clientX: 400, button: 0 });
  fireEvent.pointerMove(edge(), { clientX: 4000 });
  fireEvent.lostPointerCapture(edge());
  expect(now()).toBe(620);
  cleanup();
  render(<Edge />);
  expect(now()).toBe(620);
  fireEvent.doubleClick(edge());
  expect(now()).toBe(before);
});

it("can be done with the keyboard, and does not trip over what is stored", () => {
  localStorage.setItem("trip-widths", "null");
  render(<Edge />);
  const before = now();
  fireEvent.keyDown(edge(), { key: "ArrowRight" });
  expect(now()).toBe(before + 20);
  fireEvent.keyDown(edge(), { key: "ArrowLeft" });
  expect(now()).toBe(before);
});

const trip = parseTrip({
  id: "t",
  request: { destination: "Phú Yên" },
  itinerary: { start_date: "2026-12-23", days: [1, 2, 3].map((day_number) => ({ day_number, activities: [] })) },
});

it("shows the chance of rain of each day that has a forecast, and goes to that day", () => {
  const onSelect = vi.fn();
  render(<WeatherPanel trip={trip} selected={1} onSelect={onSelect} weather={{ 1: { min: 22, max: 27, rain: 60, sky: "rain", wet: "mưa vừa, buổi chiều" }, 2: { min: 21, max: 26, rain: null } }} />);
  expect(screen.getByRole("button", { name: "Ngày 1, Thứ Tư 23/12: Có mưa, 22–27°C, khả năng mưa 60%: mưa vừa, buổi chiều" }).getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByText("?")).toBeTruthy();
  expect(document.querySelector(".weather-note")!.textContent).toBe("Ngày 1: mưa vừa, buổi chiều");
  expect(screen.queryByRole("button", { name: /Ngày 3/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /Ngày 2/ }));
  expect(onSelect).toHaveBeenCalledWith(2);
  fireEvent.click(screen.getByRole("button", { name: /Thời tiết/ }));
  expect(screen.getByText("mưa 60%")).toBeTruthy();
  cleanup();
  render(<WeatherPanel trip={trip} selected={1} onSelect={onSelect} weather={{}} />);
  expect(screen.queryByLabelText("Thời tiết")).toBeNull();
});
