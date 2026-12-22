import { expect, it } from "vitest";
import { safeNextPath, withAuthError } from "./nextPath";

it("keeps a path inside the app", () => {
  expect(safeNextPath("/trip/abc?x=1")).toBe("/trip/abc?x=1");
});

it.each([null, "", "https://evil.com", "//evil.com", "/\\evil.com", "/\t/evil.com", "trip/abc"])(
  "sends %j home",
  (value) => expect(safeNextPath(value)).toBe("/"),
);

it("adds the error flag to paths with and without a query", () => {
  expect(withAuthError("/trip/a")).toBe("/trip/a?auth_error=1");
  expect(withAuthError("/trip/a?x=1")).toBe("/trip/a?x=1&auth_error=1");
});
