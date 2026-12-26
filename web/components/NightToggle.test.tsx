import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { LOOK_SCRIPT } from "@/lib/lookScript";

const page = document.documentElement;
/** A device that is light or dark, and can change. */
const device = { matches: false, change: () => {} };

beforeEach(() => {
  device.matches = false;
  vi.resetModules();
  vi.stubGlobal("matchMedia", () => ({
    get matches() {
      return device.matches;
    },
    addEventListener: (_: string, listener: () => void) => (device.change = listener),
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
  delete page.dataset.theme;
  delete page.dataset.dark;
});
const open = async () => {
  const { default: NightToggle } = await import("./NightToggle");
  const { default: TextLook } = await import("./TextLook");
  new Function(LOOK_SCRIPT)();
  render(<><NightToggle /><TextLook /></>);
};
const isDark = () => page.hasAttribute("data-dark");

it("turns the page dark with one click, and is still dark the next time", async () => {
  await open();
  expect(isDark()).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Tối" }));
  expect(isDark()).toBe(true);
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Tối", hidden: true }).checked).toBe(true);

  delete page.dataset.theme;
  delete page.dataset.dark;
  new Function(LOOK_SCRIPT)();
  expect(isDark()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Sáng" }));
  expect(isDark()).toBe(false);
});

it("follows the device until a look is chosen", async () => {
  device.matches = true;
  await open();
  expect(isDark()).toBe(true);
  act(() => {
    device.matches = false;
    device.change();
  });
  expect(isDark()).toBe(false);
  expect(screen.getByRole("button", { name: "Tối" })).toBeTruthy();

  fireEvent.click(screen.getByRole("radio", { name: "Sáng", hidden: true }));
  act(() => {
    device.matches = true;
    device.change();
  });
  expect(isDark()).toBe(false);
  fireEvent.click(screen.getByRole("radio", { name: "Theo máy", hidden: true }));
  expect(isDark()).toBe(true);
  expect(localStorage.length).toBe(0);
});
