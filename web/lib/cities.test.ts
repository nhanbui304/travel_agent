import { expect, it } from "vitest";
import { findCity } from "./cities";

it("finds a city however its name is typed", () => {
  for (const text of ["Đà Lạt", " da lat ", "ĐÀ LẠT", "Thành phố Đà Lạt"]) expect(findCity(text)?.name).toBe("Đà Lạt");
  for (const text of ["TP. HCM", "tp hcm", "Sài Gòn", "Thành phố Hồ Chí Minh"]) expect(findCity(text)?.name).toBe("TP HCM");
});

it("does not guess", () => {
  for (const text of ["", "Đà", "Đà Lạt và Nha Trang", "Atlantis"]) expect(findCity(text)).toBeNull();
});

it("knows cities abroad and their country", () => {
  expect(findCity("Singapore")?.country).toBe("SG");
  expect(findCity("taipei")).toBe(findCity("Đài Bắc"));
  expect(findCity("Huế")?.country).toBeUndefined();
});

it("knows the added Vietnamese towns without a home sign", () => {
  for (const name of ["Cô Tô", "Phú Quý", "Pù Luông", "Hồ Tràm", "Đồng Tháp", "Nam Du", "Quảng Bình", "Ba Bể"]) {
    const city = findCity(name);
    expect(city?.name).toBe(name);
    expect(city?.country).toBeUndefined();
    expect(city?.sign).toBeUndefined();
  }
});
