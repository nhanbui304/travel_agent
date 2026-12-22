import { expect, it } from "vitest";
import { quotaText } from "./jobs";

it("says what is left, and when there is more", () => {
  expect(quotaText({ remaining: 4, weekly: 5, today: 2 })).toBe("AI lập lịch miễn phí: hôm nay còn 2 lượt, tuần này còn 4/5.");
  expect(quotaText({ remaining: 3, weekly: 5, today: 0 })).toMatch(/mai có lượt mới.*không giới hạn/);
  expect(quotaText({ remaining: 0, weekly: 5, today: 0 })).toMatch(/thứ Hai/);
});
