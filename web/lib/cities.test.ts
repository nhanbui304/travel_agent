import { expect, it } from "vitest";
import { findCity } from "./cities";

it("finds a city however its name is typed", () => {
  for (const text of ["Đà Lạt", " da lat ", "ĐÀ LẠT", "Thành phố Đà Lạt"]) expect(findCity(text)?.name).toBe("Đà Lạt");
  for (const text of ["TP. HCM", "tp hcm", "Sài Gòn", "Thành phố Hồ Chí Minh"]) expect(findCity(text)?.name).toBe("TP HCM");
});

it("does not guess", () => {
  for (const text of ["", "Đà", "Đà Lạt và Nha Trang", "Paris"]) expect(findCity(text)).toBeNull();
});
