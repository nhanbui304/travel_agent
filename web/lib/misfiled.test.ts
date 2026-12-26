import { expect, it } from "vitest";
import { isMisfiled } from "./misfiled";

/** Names as they stand in OpenStreetMap, under the kind they have there. */
const WRONG: Record<string, string[]> = {
  museum: ["Ngộ quán", "Ngộ quán".normalize("NFD"), "Showroom", "Some Motobikes", "Nhà Pháp gần tu viện bỏ hoang", "Nhà Thiếu Nhi Quận 1"],
  artwork: ["bún đỏ Thu", "milano cafe 233 nguyen van linh", "Tạp hóa", "Romanhotel", "bến xe Đà Nẵng", "11.94083, 108.470294"],
  attraction: ["Khỉ vàng", "Voi", "Công", "Công Việt Nam", "Gà rừng tai đỏ", "Phở Bình", "Cambodia Bus Companies (many)"],
  viewpoint: ["Viewpoint blocked October 2026", "Rào chắn"],
  department_store: ["Gas NGUYÊN KHANG", "Cơm 75", "Tạp Hóa Mai", "Lotteria", "số 7 yên thái"],
  supermarket: ["Pizza Hut", "FPT Shop", "Siêu thị Điện máy Nguyễn Kim"],
  marketplace: ["Circle K", "Phan Chu Trinh"],
  convenience: ["Quán nước", "Vinny's coffee"],
  hotel: ["Nhà Hàng Essence", "Oriana Restaurant"],
  guest_house: ["Mai Spa", "Little View Restaurant"],
};
const RIGHT: Record<string, string[]> = {
  museum: ["Bảo tàng Thế giới Cà phê", "Hội quán vịnh Nha Trang", "Nhà cổ Phùng Hưng", "Tan Ky", "Viện Cơ Mật - Tam Toà", "Crazy House", "Bảo tàng Công an Hà Nội"],
  artwork: ["Tượng Bác Hồ Với Thiếu Nhi", "Quan Thế Âm Bồ Tát", "Tượng đài Công an nhân dân", "Bia đá", "Phòng Tranh Gia Bảo"],
  attraction: ["Công viên Bãi Trước", "Hổ Quyền", "Hội quán Triều Châu", "Chợ vải Hội An", "Thác Datanla", "Ga Đà Lạt", "Chùa Báo Quốc", "Quan Công Miếu"],
  viewpoint: ["Thung Lũng Tình Yêu", ""],
  department_store: ["Takashimaya", "AEON Xuân Thủy"],
  supermarket: ["Co.opmart Nhiêu Lộc", "WinMart", "Bách Hóa Xanh", "GO! Da Lat"],
  mall: ["Vincom Phạm Ngọc Thạch", "LotteMart"],
  marketplace: ["Chợ Đà Lạt", "Phu Quoc Night Market"],
  convenience: ["WinMart+", "Circle K", "Brio mart and coffee", ""],
  hotel: ["Casanova Dalat Hotel & Coffee", "Khách Sạn Rosa & Spa", "Rising Dragon"],
};
const ABROAD: Record<string, string[]> = {
  museum: ["Louvre", "Tate Modern", "Museum of Coffee"],
  attraction: ["Tour Eiffel", "Hotel de Ville", "Marina Bay", "Abbey Road Studios"],
  artwork: ["Charging Bull"],
  supermarket: ["Monoprix"],
  department_store: ["Harrods"],
  hotel: ["Ritz"],
};
const of = (places: Record<string, string[]>) => Object.entries(places).flatMap(([sort, names]) => names.map((name) => [sort, name] as const));

it.each(of(WRONG))("%s: %s is something else", (sort, name) => expect(isMisfiled(sort, name, true)).toBe(true));
it.each(of(RIGHT))("%s: %s stays", (sort, name) => expect(isMisfiled(sort, name, true)).toBe(false));
it.each(of(ABROAD))("abroad, %s: %s stays", (sort, name) => expect(isMisfiled(sort, name, false)).toBe(false));
it("leaves out an eatery abroad as well", () => expect(isMisfiled("museum", "Corner Café", false)).toBe(true));
