import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { LOOK_SCRIPT } from "@/lib/lookScript";
import TextLook from "./TextLook";

const page = document.documentElement;
afterEach(() => {
  cleanup();
  localStorage.clear();
  delete page.dataset.size;
  delete page.dataset.font;
});

it("changes the size and the lettering of the whole page, and keeps them", () => {
  render(<TextLook />);
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Vừa", hidden: true }).checked).toBe(true);
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Biển báo", hidden: true }).checked).toBe(true);
  fireEvent.click(screen.getByRole("radio", { name: "Lớn", hidden: true }));
  fireEvent.click(screen.getByRole("radio", { name: "Tròn trịa", hidden: true }));
  expect({ ...page.dataset }).toEqual({ size: "large", font: "round" });
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Lớn", hidden: true }).checked).toBe(true);

  delete page.dataset.size;
  delete page.dataset.font;
  // What the page runs before it draws anything.
  new Function(LOOK_SCRIPT)();
  expect({ ...page.dataset }).toEqual({ size: "large", font: "round" });
});

it("goes back to how it was made", () => {
  render(<TextLook />);
  fireEvent.click(screen.getByRole("radio", { name: "Rất lớn", hidden: true }));
  fireEvent.click(screen.getByRole("radio", { name: "Vừa", hidden: true }));
  expect({ ...page.dataset }).toEqual({});
  expect(localStorage.length).toBe(0);
});
