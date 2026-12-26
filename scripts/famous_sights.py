"""Makes the *.famous.json.gz files of src/travel_agent/data/open_places: famous sights of 92 towns in Việt Nam.

Positions come from Wikidata for those in WIKIDATA, else from local open data (OSM/Overture), then OpenStreetMap Nominatim (1 req/s, cached
under .agent/tasks/free-sights/nominatim-cache.json). Never guesses coordinates.

	python scripts/famous_sights.py
	python scripts/famous_sights.py "Hà Nội" "Đà Lạt"
	python scripts/famous_sights.py --local-only
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import time

import httpx

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))

from open_places import TOWNS, write  # noqa: E402
from travel_agent.models.place import haversine_km, normalize_name  # noqa: E402
from travel_agent.services import open_places as open_places_svc  # noqa: E402
from travel_agent.services.web_places import _NOMINATIM, Nominatim  # noqa: E402

CACHE_PATH = ROOT / ".agent/tasks/free-sights/nominatim-cache.json"
MAX_KM = 60.0
AMBIGUOUS_KM = 3.0
VN_LAT = (8.0, 23.5)
VN_LON = (102.0, 110.0)

# Best-known sights, nature, beaches, theme parks, viewpoints, markets, and walking streets per town,
# ordered most famous first. Alternatives after "|" are tried when looking up the position; the first is saved.
FAMOUS: dict[str, list[str]] = {
	"Hà Nội": [
		"Hồ Hoàn Kiếm | Hồ Gươm",
		"Đền Ngọc Sơn",
		"Phố cổ Hà Nội",
		"Văn Miếu - Quốc Tử Giám | Văn Miếu Quốc Tử Giám | Văn Miếu",
		"Lăng Chủ tịch Hồ Chí Minh | Lăng Bác",
		"Chùa Một Cột",
		"Hoàng thành Thăng Long",
		"Chùa Trấn Quốc",
		"Hồ Tây",
		"Nhà thờ Lớn Hà Nội | Nhà thờ Chính tòa Thánh Giuse",
		"Nhà tù Hỏa Lò | Di tích Nhà tù Hỏa Lò",
		"Chùa Hương",
		"Chợ Đồng Xuân",
		"Bảo tàng Dân tộc học Việt Nam",
		"Nhà hát Lớn Hà Nội",
		"Thành Cổ Loa",
		"Cầu Long Biên",
		"Cầu Thê Húc",
		"Quảng trường Ba Đình",
		"Phủ Tây Hồ",
		"Bảo tàng Phụ nữ Việt Nam",
		"Bảo tàng Mỹ thuật Việt Nam",
		"Bảo tàng Lịch sử Quốc gia",
		"Làng gốm Bát Tràng | Bảo tàng Gốm Bát Tràng | Bát Tràng Museum",
		"Làng cổ Đường Lâm",
		"Công viên Thống Nhất",
	],
	"TP HCM": [
		"Dinh Độc Lập | Hội trường Thống Nhất",
		"Chợ Bến Thành",
		"Địa đạo Củ Chi",
		"Nhà thờ Đức Bà Sài Gòn | Nhà thờ Chính tòa Đức Bà Sài Gòn | Nhà thờ Đức Bà",
		"Bưu điện Trung tâm Sài Gòn | Bưu điện Thành phố Hồ Chí Minh",
		"Phố đi bộ Nguyễn Huệ | Đường đi bộ Nguyễn Huệ | Quảng trường Nguyễn Huệ",
		"Bảo tàng Chứng tích Chiến tranh",
		"Bến Nhà Rồng | Bảo tàng Hồ Chí Minh - Chi nhánh Thành phố Hồ Chí Minh",
		"Thảo Cầm Viên Sài Gòn",
		"Nhà hát Thành phố Hồ Chí Minh | Nhà hát Thành phố | Nhà hát Lớn Sài Gòn",
		"Phố đi bộ Bùi Viện | Phố Tây Bùi Viện",
		"Chùa Ngọc Hoàng | Chùa Phước Hải",
		"Landmark 81 | Công viên Vinhomes Central Park",
		"Đường sách Nguyễn Văn Bình | Đường Sách | Đường sách Thành phố Hồ Chí Minh",
		"Chợ Bình Tây | Chợ Lớn",
		"Bảo tàng Mỹ thuật Thành phố Hồ Chí Minh | Bảo tàng Mỹ thuật TP.HCM",
		"Bảo tàng Lịch sử Thành phố Hồ Chí Minh",
		"Chùa Vĩnh Nghiêm",
		"Khu dự trữ sinh quyển Cần Giờ",
		"Công viên Văn hóa Đầm Sen",
		"Khu du lịch Văn hóa Suối Tiên | Khu du lịch Suối Tiên",
		"Công viên Bến Bạch Đằng | Bến Bạch Đằng",
		"Cầu Ánh Sao",
		"Nhà thờ Tân Định",
		"Chùa Việt Nam Quốc Tự | Việt Nam Quốc Tự",
	],
	"Đà Nẵng": [
		"Cầu Rồng",
		"Cầu Vàng",
		"Bà Nà Hills | Sun World Ba Na Hills | Cầu Vàng",
		"Ngũ Hành Sơn | Danh thắng Ngũ Hành Sơn",
		"Bãi biển Mỹ Khê | Bãi Mỹ Khê",
		"Bán đảo Sơn Trà | Núi Sơn Trà",
		"Chùa Linh Ứng Bãi Bụt",
		"Đèo Hải Vân",
		"Bảo tàng Điêu khắc Chăm | Bảo tàng Nghệ thuật Điêu khắc Chăm Đà Nẵng | Bảo tàng Điêu khắc Chăm Đà Nẵng",
		"Cầu Tình Yêu | Cầu Tình Yêu Đà Nẵng",
		"Chợ Hàn",
		"Chợ Cồn",
		"Cầu Sông Hàn",
		"Đỉnh Bàn Cờ",
		"Bãi biển Non Nước | Bãi tắm Non Nước | Non Nuoc Beach",
		"Công viên Châu Á | Asia Park | Da Nang Downtown",
		"Công viên Biển Đông",
		"Nhà thờ Chính tòa Đà Nẵng | Nhà thờ Con Gà Đà Nẵng",
		"Suối khoáng nóng Núi Thần Tài | Công viên Suối khoáng nóng Núi Thần Tài",
		"Chợ đêm Sơn Trà",
		"Bảo tàng Đà Nẵng",
		"Rạn Nam Ô | Bãi biển Nam Ô",
		"Ghềnh Bàng",
		"Hải đăng Tiên Sa",
		"Bãi biển Xuân Thiều",
	],
	"Hội An": [
		"Phố cổ Hội An | Khu phố cổ Hội An",
		"Chùa Cầu | Cầu Nhật Bản",
		"Rừng dừa Bảy Mẫu | Rừng dừa Cẩm Thanh",
		"Bãi biển An Bàng | An Bang Beach",
		"Cù Lao Chàm | Đảo Cù Lao Chàm",
		"Thánh địa Mỹ Sơn | Khu đền tháp Mỹ Sơn",
		"Hội quán Phúc Kiến",
		"Nhà cổ Tấn Ký",
		"Chợ đêm Hội An",
		"Chợ Hội An",
		"Làng rau Trà Quế",
		"Làng gốm Thanh Hà",
		"Bãi biển Cửa Đại",
		"Hội quán Quảng Đông | Hội Quán Quảng Triệu",
		"Nhà cổ Phùng Hưng | Phung Hung Ancient House",
		"Hội quán Triều Châu",
		"Công viên Ấn tượng Hội An | Đảo Ký ức Hội An",
		"VinWonders Nam Hội An",
		"Bảo tàng Văn hóa Dân gian Hội An",
		"Nhà thờ Tộc Trần",
		"Chùa Chúc Thánh",
		"Làng mộc Kim Bồng",
	],
	"Huế": [
		"Đại Nội Huế | Hoàng thành Huế | Kinh thành Huế",
		"Chùa Thiên Mụ",
		"Lăng Khải Định",
		"Lăng Minh Mạng | Lăng Minh Mạng - Hoàng Đế Thứ 2 Triều Nguyễn",
		"Lăng Tự Đức",
		"Cầu Trường Tiền | Cầu Tràng Tiền",
		"Chợ Đông Ba",
		"Đồi Vọng Cảnh | Vong Canh Hill",
		"Phá Tam Giang",
		"Trường Quốc Học Huế | Bia Quốc Học",
		"Cung An Định",
		"Bãi biển Thuận An",
		"Đồi Thiên An",
		"Chùa Từ Hiếu",
		"Lăng Gia Long",
		"Đầm Lăng Cô",
		"Đàn Nam Giao",
		"Điện Hòn Chén",
		"Bảo tàng Cổ vật Cung đình Huế",
		"Hổ Quyền",
		"Cầu ngói Thanh Toàn",
		"Chùa Huyền Không Sơn Thượng | Huyền Không Sơn Thượng",
		"Phố đi bộ Nguyễn Đình Chiểu",
		"Chùa Báo Quốc",
		"Đầm Chuồn",
	],
	"Đà Lạt": [
		"Hồ Xuân Hương",
		"Quảng trường Lâm Viên",
		"Chợ đêm Đà Lạt | Chợ Đà Lạt",
		"Thác Datanla",
		"Núi Langbiang | Đỉnh Langbiang | Langbiang",
		"Ga Đà Lạt",
		"Thiền viện Trúc Lâm Đà Lạt | Thiền viện Trúc Lâm",
		"Hồ Tuyền Lâm",
		"Chùa Linh Phước",
		"Nhà thờ Con Gà | Nhà thờ Chính tòa Đà Lạt",
		"Đồi chè Cầu Đất | Cầu Đất Farm",
		"Thung lũng Tình Yêu",
		"Dinh Bảo Đại | Dinh III Bảo Đại",
		"Biệt thự Hằng Nga | Crazy House",
		"Nhà thờ Domaine de Marie",
		"Vườn hoa Thành phố Đà Lạt",
		"Thác Pongour",
		"Thác Voi | Thác Liêng Rơwoa",
		"Thác Prenn",
		"Đường hầm Điêu khắc | Đường hầm điêu khắc-du lịch | Đường hầm Đất Sét",
		"Đồi Thiên Phúc Đức",
		"Đồi Robin | Cáp treo Đà Lạt",
		"Làng Cù Lần",
		"Thác Cam Ly",
		"Dinh I Đà Lạt | Dinh I Bảo Đại",
	],
	"Vũng Tàu": [
		"Tượng Chúa Kitô Vua | Tượng Chúa Giang Tay",
		"Bãi Sau | Bãi Thùy Vân",
		"Hải đăng Vũng Tàu",
		"Mũi Nghinh Phong",
		"Bạch Dinh",
		"Bãi Trước | Bãi Tầm Dương",
		"Hòn Bà",
		"Đồi Con Heo",
		"Thích Ca Phật Đài",
		"Khu du lịch Hồ Mây | Hồ Mây Park",
		"Bãi Dứa",
		"Bãi Dâu",
		"Niết Bàn Tịnh Xá",
		"Bảo tàng Vũ khí Cổ Robert Taylor",
		"Chợ Xóm Lưới",
		"Đền Thánh Đức Mẹ Bãi Dâu",
		"Bến thuyền Marina | Vũng Tàu Marina",
		"Đảo Long Sơn | Nhà Lớn Long Sơn",
		"Công viên Bãi Trước",
		"Hồ Đá Xanh",
		"Chùa Quan Thế Âm Bồ Tát | Phổ Đà Sơn Quan Âm Bồ Tát Tự | Chùa quán thế âm",
		"Bảo tàng Bà Rịa - Vũng Tàu",
	],
	"Nha Trang": [
		"VinWonders Nha Trang | Vinpearl Land Nha Trang",
		"Tháp Bà Ponagar",
		"Chùa Long Sơn | Long Son Pagoda",
		"Bãi biển Nha Trang",
		"Viện Hải dương học Nha Trang | Bảo tàng Hải dương học Nha Trang | Viện Hải dương học",
		"Hòn Chồng",
		"Nhà thờ Đá Nha Trang | Nhà thờ Chính tòa Kitô Vua | Nhà thờ Núi",
		"Hòn Mun | Đảo Hòn Mun",
		"Hòn Tằm | Đảo Hòn Tằm",
		"Chợ Đầm",
		"Tháp Trầm Hương | Quảng trường 2 Tháng 4",
		"Chợ đêm Nha Trang",
		"Hòn Miễu | Thủy cung Trí Nguyên",
		"Đảo Khỉ Nha Trang | Đảo Hòn Lao | Hòn Lao",
		"Bãi Dài Nha Trang | Bãi Dài",
		"Bãi biển Dốc Lết | Bãi Dốc Lết",
		"Khu du lịch Ba Hồ | Suối Ba Hồ",
		"Bảo tàng Khánh Hòa",
		"Đảo Hòn Tre | Hòn Tre",
		"Bãi Tranh",
		"Nhà hát Đó",
	],
	"Phú Quốc": [
		"Grand World Phú Quốc | Grand World Phú Quốc - Thành Phố Không Ngủ | Quảng trường biển Grand World",
		"VinWonders Phú Quốc",
		"Vinpearl Safari Phú Quốc",
		"Bãi Sao",
		"Cáp treo Hòn Thơm | Sun World Hon Thom | Hòn Thơm",
		"Chợ đêm Phú Quốc",
		"Dinh Cậu | Miếu Dinh Cậu",
		"Bãi Khem | Bãi Kem",
		"Bãi Trường",
		"Bãi Dài Phú Quốc | Bãi Dài",
		"Làng chài Hàm Ninh | Cầu tàu Hàm Ninh",
		"Nhà tù Phú Quốc | Di tích Nhà tù Phú Quốc",
		"Hòn Móng Tay",
		"Hòn Mây Rút | Hòn Mây Rút Trong",
		"Chùa Hộ Quốc | Thiền viện Trúc Lâm Hộ Quốc",
		"Suối Tranh | Khu du lịch Suối Tranh",
		"Mũi Gành Dầu",
		"Làng chài Rạch Vẹm | Bãi biển Rạch Vẹm",
		"Hòn Gầm Ghì | Hòn Dăm Ngang",
		"Bãi Ông Lang",
		"Vườn quốc gia Phú Quốc",
		"Suối Đá Bàn",
		"Cầu Hôn Phú Quốc | Cầu Hôn",
	],
	"Sa Pa": [
		"Đỉnh Fansipan | Núi Fansipan | Fansipan",
		"Bản Cát Cát",
		"Nhà thờ Đá Sa Pa",
		"Núi Hàm Rồng",
		"Đèo Ô Quy Hồ | Đèo Trạm Tôn",
		"Thung lũng Mường Hoa",
		"Bản Tả Van | Tả Van",
		"Thác Bạc",
		"Thác Tình Yêu",
		"Quảng trường Sa Pa | Sân Quần Sa Pa",
		"Hồ Sa Pa | Hồ Mắt Ngọc",
		"Bản Tả Phìn | Tả Phìn",
		"Cầu kính Rồng Mây | Rong May Glass Bridge",
		"Bản Lao Chải | Lao Chải",
		"Bãi đá cổ Sa Pa",
		"Chợ Sa Pa",
		"Chợ đêm Sa Pa",
		"Tu viện cổ Tả Phìn | Tu Viện Tả Phìn",
		"Bản Sín Chải | Sín Chải",
		"Cổng trời Ô Quy Hồ",
		"Hang Tiên Sa Pa | Động Tả Phìn",
	],
	"Hạ Long": [
		"Vịnh Hạ Long",
		"Sun World Hạ Long | Công viên Rồng | Dragon Park",
		"Bảo tàng Quảng Ninh",
		"Bãi biển Bãi Cháy | Bãi tắm Bãi Cháy",
		"Hang Sửng Sốt",
		"Đảo Ti Tốp | Hòn Ti Tốp | G. X. Ti Tốp",
		"Đảo Tuần Châu",
		"Động Thiên Cung",
		"Hang Đầu Gỗ",
		"Núi Bài Thơ",
		"Cầu Bãi Cháy",
		"Chợ đêm Hạ Long",
		"Cáp treo Nữ Hoàng",
		"Vịnh Bái Tử Long",
		"Làng chài Cửa Vạn",
		"Hang Luồn",
		"Chùa Long Tiên",
		"Hòn Trống Mái | Hòn Gà Chọi",
		"Chùa Ba Vàng",
		"Khu di tích Yên Tử | Chùa Đồng Yên Tử | Núi Yên Tử",
		"Đền Cửa Ông",
		"Công viên Hoa Hạ Long",
	],
	"Ninh Bình": [
		"Khu du lịch sinh thái Tràng An | Tràng An",
		"Tam Cốc - Bích Động | Tam Cốc",
		"Chùa Bái Đính",
		"Hang Múa | Núi Ngọa Long",
		"Cố đô Hoa Lư",
		"Đầm Vân Long | Khu bảo tồn thiên nhiên Vân Long",
		"Vườn quốc gia Cúc Phương",
		"Vườn chim Thung Nham | Khu du lịch sinh thái Thung Nham",
		"Nhà thờ đá Phát Diệm | Nhà thờ Chính tòa Phát Diệm",
		"Chùa Bích Động",
		"Tuyệt Tịnh Cốc | Động Am Tiên",
		"Phố cổ Hoa Lư",
		"Núi Non Nước",
		"Đền Thái Vi | Thai Vi",
		"Đền Vua Đinh Tiên Hoàng",
		"Đền Vua Lê Đại Hành",
		"Động Thiên Hà",
		"Hồ Đồng Chương",
		"Chùa Non Nước",
		"Động Hoa Lư | Thung Lau",
	],
	"Phú Yên": [
		"Ghềnh Đá Đĩa | Gành Đá Đĩa",
		"Mũi Điện | Hải đăng Mũi Điện | Mũi Đại Lãnh",
		"Bãi Xép",
		"Tháp Nhạn",
		"Đầm Ô Loan",
		"Nhà thờ Mằng Lăng",
		"Tháp Nghinh Phong | Quảng trường Nghinh Phong",
		"Vịnh Vũng Rô",
		"Hòn Yến",
		"Bãi Môn",
		"Cầu gỗ Ông Cọp",
		"Đảo Hòn Nưa | Hòn Nưa",
		"Vịnh Xuân Đài",
		"Cao nguyên Vân Hòa",
		"Kè chắn sóng Xóm Rớ",
		"Bãi biển Tuy Hòa",
		"Núi Chóp Chài",
		"Hòn Chùa",
		"Gành Đèn | Hải đăng Gành Đèn",
		"Chùa Thanh Lương",
	],
	"Quy Nhơn": [
		"Kỳ Co | Bãi Kỳ Co",
		"Eo Gió",
		"Tháp Đôi Quy Nhơn | Tháp Đôi",
		"Ghềnh Ráng Tiên Sa | Ghềnh Ráng | Bãi tắm Hoàng Hậu",
		"Đảo Hòn Khô | Hòn Khô",
		"Tháp Bánh Ít",
		"Đồi cát Phương Mai",
		"Cù Lao Xanh | Đảo Cù Lao Xanh",
		"FLC Zoo Safari Park Quy Nhơn",
		"Chùa Ông Núi | Chùa Linh Phong",
		"Trung tâm Khám phá Khoa học Quy Nhơn | ExploraScience Quy Nhon",
		"Quảng trường Nguyễn Tất Thành",
		"Bãi biển Quy Nhơn",
		"Làng chài Nhơn Lý",
		"Cầu Thị Nại",
		"Mộ Hàn Mặc Tử",
		"Tịnh xá Ngọc Hòa",
		"Khu du lịch Trung Lương | Bãi biển Trung Lương",
		"Bảo tàng Quang Trung",
		"Chùa Thiên Hưng",
	],
	"Phan Thiết": [
		"Đồi cát bay Mũi Né | Đồi cát Đỏ",
		"Bàu Trắng | Đồi cát Trắng",
		"Suối Tiên Mũi Né | Suối Tiên",
		"Làng chài Mũi Né",
		"Tháp Poshanu | Tháp Chăm Pô Sah Inư | Tháp Pô Sah Inư",
		"Bãi đá Ông Địa",
		"Hải đăng Kê Gà | Mũi Kê Gà",
		"Trường Dục Thanh | Khu di tích Dục Thanh",
		"Bãi biển Mũi Né | Bãi biển Hàm Tiến",
		"Bãi Rạng",
		"Núi Tà Cú | Chùa Linh Sơn Trường Thọ",
		"Hòn Rơm",
		"Dinh Vạn Thủy Tú",
		"Bảo tàng Nước mắm Làng Chài Xưa",
		"Bãi biển Đồi Dương",
		"Chợ Phan Thiết | Chợ lớn Phan Thiết",
		"Công viên Tượng Cát Forgotten Land",
		"Bãi biển Cổ Thạch",
		"Chùa Cổ Thạch | Chùa hang cổ thạch",
	],
	"Phan Rang": [
		"Vịnh Vĩnh Hy | Vịnh Vĩnh Hy, Ninh Thuận, Việt Nam",
		"Hang Rái | Hang Rái - Vĩnh Hy, Phan Rang, Ninh Thuận",
		"Tháp Po Klong Garai | Tháp Pô Klong Garai",
		"Đồi cát Nam Cương",
		"Bãi biển Ninh Chữ",
		"Vườn quốc gia Núi Chúa",
		"Mũi Dinh",
		"Bãi Kinh",
		"Bãi Nước Ngọt",
		"Hòn Đỏ",
		"Làng gốm Bàu Trúc",
		"Làng dệt thổ cẩm Mỹ Nghiệp",
		"Đồng cừu An Hòa",
		"Trùng Sơn Cổ Tự",
		"Đầm Nại",
		"Bảo tàng Ninh Thuận",
		"Bãi Bình Tiên | Khu du lịch Bình Tiên",
		"Tháp Po Rome | Tháp Pô Rômê",
		"Công viên Biển Bình Sơn",
	],
	"Cần Thơ": [
		"Chợ nổi Cái Răng",
		"Bến Ninh Kiều | Công Viên Bến Ninh Kiều",
		"Nhà cổ Bình Thủy",
		"Cầu đi bộ Cần Thơ | Cầu Tình Yêu Cần Thơ",
		"Thiền viện Trúc Lâm Phương Nam",
		"Cồn Sơn",
		"Chùa Ông Cần Thơ | Chùa Ông",
		"Chợ đêm Tây Đô",
		"Bảo tàng Cần Thơ",
		"Chợ cổ Cần Thơ",
		"Khu du lịch Mỹ Khánh | Làng du lịch Mỹ Khánh",
		"Cầu Cần Thơ",
		"Đền thờ Vua Hùng Cần Thơ | Đền thờ Vua Hùng",
		"Chùa Munirensay | Chùa Muni Răngsây",
		"Bãi tắm Cần Thơ",
		"Công viên Lưu Hữu Phước",
		"Đình Bình Thủy",
		"Vườn cò Bằng Lăng",
	],
	"Buôn Ma Thuột": [
		"Bảo tàng Thế giới Cà phê",
		"Thác Dray Nur",
		"Thác Dray Sáp",
		"Buôn Đôn | Khu Du Lich Ban Don | Ban don | Khu du lịch Cầu Treo Buôn Đôn",
		"Hồ Lắk",
		"Đá Voi Mẹ | Đá Voi Yang Tao",
		"Bảo tàng Đắk Lắk",
		"Chùa Sắc Tứ Khải Đoan | Chùa Khải Đoan",
		"Buôn Ako Dhong | Buôn Cô Thôn",
		"Đường sách Cà phê Buôn Ma Thuột",
		"Tượng đài Chiến thắng Buôn Ma Thuột | Ngã sáu Ban Mê",
		"Làng Cà phê Trung Nguyên",
		"Hồ Ea Kao",
		"Khu du lịch Ko Tam",
		"Thác Thủy Tiên",
		"Nhà đày Buôn Ma Thuột",
		"Nhà thờ Chính tòa Buôn Ma Thuột | Nhà thờ Chính toà Ban Mê Thuột",
	],
	"Pleiku": [
		"Biển Hồ T'Nưng | Biển Hồ | Hồ T'Nưng",
		"Biển Hồ Chè",
		"Chùa Minh Thành",
		"Núi lửa Chư Đăng Ya | Chư Đăng Ya",
		"Quảng trường Đại Đoàn Kết | Đại Đoàn Kết",
		"Công viên Diên Hồng",
		"Thác Phú Cường",
		"Hàng thông trăm tuổi | Đồi chè Biển Hồ",
		"Đập Tân Sơn",
		"Bảo tàng tỉnh Gia Lai | Bảo tàng Pleiku",
		"Nhà tù Pleiku",
		"Chùa Bửu Minh | Buu Minh Pagoda",
		"Núi Hàm Rồng Gia Lai | Núi Hàm Rồng",
		"Hồ Đức An",
		"Công viên Đồng Xanh | Dong Xanh Park",
		"Nhà thờ Chính tòa Pleiku | Nhà thờ Đức An",
	],
	"Măng Đen": [
		"Thác Pa Sỹ | Khu du lịch sinh thái Thác Pa Sỹ",
		"Hồ Đắk Ke | Hồ Đăk Ke",
		"Chùa Khánh Lâm",
		"Đức Mẹ Măng Đen | Trung Tâm Hành Hương Đức Mẹ Măng Đen | Nhà thờ Đức Mẹ Măng Đen",
		"Rừng thông Măng Đen | Khu du lịch sinh thái Măng Đen",
		"Làng du lịch cộng đồng Kon Pring",
		"Hồ Đam Bri Măng Đen",
		"Thác Lô Ba",
		"Quảng trường Măng Đen",
		"Chợ Măng Đen | Chợ Kon Plông",
		"Thác Ba Tầng",
	],
	"Hà Giang": [
		"Đèo Mã Pí Lèng",
		"Sông Nho Quế | Hẻm Tu Sản",
		"Cột cờ Lũng Cú",
		"Phố cổ Đồng Văn",
		"Dinh thự họ Vương | Dinh Vua Mèo",
		"Cổng trời Quản Bạ | Núi đôi Quản Bạ",
		"Dốc Thẩm Mã | Thẩm Mã",
		"Làng văn hóa Lũng Cẩm | Nhà của Pao",
		"Làng Lô Lô Chải | Di tích lịch sử Lô Lô Chải | Lô Lô Chải",
		"Động Lùng Khúy | Lung Khuy Cave",
		"Rừng thông Yên Minh",
		"Chợ phiên Đồng Văn",
		"Chợ phiên Mèo Vạc",
		"Cột mốc số 0 Hà Giang | Km 0 Hà Giang",
		"Dốc Chín Khoanh",
		"Làng dệt lanh Lùng Tám",
		"Du Già | Thác Du Già",
		"Thác số 6 Hà Giang",
		"Hồ Noong",
		"Bảo tàng tỉnh Hà Giang",
	],
	"Cao Bằng": [
		"Thác Bản Giốc",
		"Khu di tích Pác Bó | Hang Pác Bó | Suối Lê Nin",
		"Động Ngườm Ngao",
		"Hồ Thang Hen",
		"Núi Mắt Thần | Núi Thủng | Mountain Angel Eye",
		"Chùa Phật Tích Trúc Lâm Bản Giốc | Truc Lam Phat Tich Pagoda",
		"Làng đá cổ Khuổi Ky | Làng đá cổ Khuổi ky",
		"Đèo Mã Phục",
		"Đèo Khau Cốc Chà | Đèo Mẻ Pia",
		"Phố đi bộ Kim Đồng | Phố Đi Bộ Ven Sông Bằng",
		"Rừng Trần Hưng Đạo | Di tích lịch sử Rừng Trần Hưng Đạo",
		"Đền Kỳ Sầm",
		"Thác Nậm Trá",
		"Quảng trường Pác Bó",
	],
	"Mộc Châu": [
		"Đồi chè Trái Tim | Đồi Chè Trái Tim",
		"Thác Dải Yếm | Thác Dải Yếm",
		"Cầu kính Bạch Long",
		"Rừng thông Bản Áng",
		"Thung lũng mận Nà Ka | Thung lũng mận Nà Ka, Mộc Châu",
		"Thác Nàng Tiên | Thác Nàng Tiên, Chiềng Khoa",
		"Thác Chiềng Khoa | Chieng khoa watefall",
		"Đỉnh Pha Luông | Núi Pha Luông",
		"Hang Dơi | Động Sơn Mộc Hương | Hang Dơi - Thị Trấn Mộc Châu",
		"Thung lũng mận Mu Náu | Thung Lũng Mận Mu Náu",
		"Chợ đêm Mộc Châu | Phố đi bộ Mộc Châu | Chợ đêm, phố đi bộ Mộc Châu",
		"Di tích Trung đoàn 52 Tây Tiến | Di Tích Lưu Niệm Trung Đoàn 52 Tây Tiến",
		"Ngũ Động Bản Ôn",
		"Thảo nguyên Mộc Châu | Nông trường Mộc Châu",
	],
	"Tam Đảo": [
		"Nhà thờ đá Tam Đảo",
		"Thác Bạc Tam Đảo | Thắc Bạc",
		"Cổng trời Tam Đảo",
		"Đền Bà Chúa Thượng Ngàn",
		"Thiền viện Trúc Lâm Tây Thiên | Thiền viện Trúc Lâm Tây Trúc",
		"Khu di tích Tây Thiên | Đền quốc mẫu tây thiên",
		"Hồ Xạ Hương",
		"Hồ Thanh Lanh",
		"Vườn quốc gia Tam Đảo",
		"Đỉnh Rùng Rình",
		"Cầu Mây Tam Đảo",
	],
	"Mai Châu": [
		"Bản Lác | Bản Lác, Mai Châu, Hòa Bình",
		"Đèo Thung Khe | Đèo Đá Trắng | Sân Cột Cờ Đỉnh Đèo Thung Khe",
		"Hang Chiều | Chieu Cave",
		"Thác Gò Lào | Go Lao waterfall",
		"Bản Pom Coọng",
		"Hang Mỏ Luông",
		"Bản Nhót",
		"Bản Văn",
		"Thác Tạt Nàng | Thàc Tạt Nàng",
		"Hồ Ba Khan | Ba Khan",
	],
	"Cát Bà": [
		"Vịnh Lan Hạ",
		"Vườn quốc gia Cát Bà",
		"Pháo đài Thần Công",
		"Bãi tắm Cát Cò 1 | Bãi Cát Cò 1",
		"Bãi tắm Cát Cò 2 | Bãi Cát Cò 2",
		"Bãi tắm Cát Cò 3 | Bãi Cát Cò 3 | Bãi biển Cát Cỏ 3",
		"Đảo Khỉ Cát Bà | Đảo Khỉ | Đảo Cát Dứa",
		"Động Trung Trang",
		"Hang Quân Y",
		"Làng chài Cái Bèo",
		"Làng cổ Việt Hải | Làng Việt Hải",
		"Bãi tắm Tùng Thu",
		"Đỉnh Ngự Lâm",
		"Đảo Nam Cát",
		"Hang Sáng Tối",
		"Chợ Cát Bà",
	],
	"Hải Phòng": [
		"Nhà hát Lớn Hải Phòng | Quảng trường Nhà Hát Lớn",
		"Bãi biển Đồ Sơn | Khu du lịch Đồ Sơn",
		"Bảo tàng Hải Phòng",
		"Ga Hải Phòng",
		"Đảo Hòn Dấu | Hải đăng Hòn Dấu",
		"Tuyệt Tình Cốc Hải Phòng | Hồ nước xanh An Sơn",
		"Chùa Dư Hàng",
		"Đền Nghè",
		"Vườn hoa Nguyễn Du | Dải trung tâm thành phố Hải Phòng",
		"Biệt thự Bảo Đại Đồ Sơn | Dinh vua Bảo Đại | Dinh Bảo Đại Đồ Sơn",
		"Hồ Tam Bạc",
		"Bạch Đằng Giang | Khu di tích lịch sử Bạch Đằng | Bảo tàng Chiến thắng Bạch Đằng",
		"Chùa Hang Đồ Sơn | Cốc Tự",
		"Núi Voi Hải Phòng | Núi Voi",
		"Đảo Bạch Long Vĩ",
		"Đình Hàng Kênh",
		"Công viên Rồng Biển | Đồi Rồng Đồ Sơn",
		"Chợ Sắt",
		"Phố đi bộ Thế Lữ",
	],
	"Quảng Bình": [
		"Động Phong Nha",
		"Động Thiên Đường",
		"Vườn quốc gia Phong Nha - Kẻ Bàng",
		"Hang Tối | Sông Chày - Hang Tối",
		"Suối Nước Moọc",
		"Bãi biển Nhật Lệ",
		"Cồn cát Quang Phú",
		"Bãi Đá Nhảy",
		"Vũng Chùa - Đảo Yến",
		"Tượng đài Mẹ Suốt",
		"Quảng Bình Quan",
		"Hang Sơn Đoòng",
		"Hang Én",
		"Hang Tám Cô",
		"Thác Gió | Vườn thực vật Phong Nha",
		"Bãi biển Bảo Ninh | Bao Ninh Beach",
		"Thành cổ Đồng Hới",
		"Nhà thờ Tam Tòa | Chứng tích nhà thờ Tam tòa | Tam Toà Church",
		"Đèo Ngang",
		"Hang Tiên",
	],
	"Côn Đảo": [
		"Nhà tù Côn Đảo | Trại Phú Hải",
		"Nghĩa trang Hàng Dương",
		"Bãi Đầm Trầu",
		"Miếu Bà Phi Yến | An Sơn Miếu",
		"Vườn quốc gia Côn Đảo",
		"Hòn Bảy Cạnh",
		"Bảo tàng Côn Đảo",
		"Chùa Núi Một | Vân Sơn Tự",
		"Cầu tàu 914 | Di tích Cầu tàu 914",
		"Mũi Cá Mập",
		"Bãi Nhát | Nhat Beach",
		"Dinh Chúa Đảo",
		"Hòn Tài",
		"Hòn Cau",
		"Bãi An Hải",
		"Bãi Ông Đụng",
		"Chuồng Cọp Pháp | Trại Phú Tường",
		"Hòn Tre Lớn",
	],
	"Lý Sơn": [
		"Cổng Tò Vò",
		"Núi Thới Lới | Đỉnh Thới Lới",
		"Đảo Bé Lý Sơn | Đảo Bé | Đảo An Bình | Cầu tàu Đảo Bé - Lý Sơn",
		"Chùa Hang Lý Sơn | Chùa Hang | Chùa Hang - Lý Sơn",
		"Hang Câu",
		"Chùa Đục",
		"Hải đăng Lý Sơn | Hải đăng Mù Cu",
		"Mù Cu | Hòn Mù Cu",
		"Hồ nước ngọt Thới Lới | Hồ Thởi Lởi",
		"Núi Giếng Tiền",
		"Nhà trưng bày Hải đội Hoàng Sa",
		"Đình làng An Hải",
	],
	"Cà Mau": [
		"Mũi Cà Mau | Đất Mũi | Công viên Văn hóa Du lịch Mũi Cà Mau",
		"Vườn quốc gia Mũi Cà Mau",
		"Vườn quốc gia U Minh Hạ",
		"Hòn Đá Bạc",
		"Đảo Hòn Khoai | Hòn Khoai",
		"Chợ nổi Cà Mau",
		"Sân chim Cà Mau | Công viên Hùng Vương | Công viên Văn hóa Hùng Vương",
		"Chùa Monivongsa Bopharam",
		"Chùa Bà Thiên Hậu Cà Mau | Chùa Bà Thiên Hậu- Tp Cà Mau | Ba Thien Hau Pagoda",
		"Chùa Phật Tổ Cà Mau | Chùa Sắc Tứ Quan Âm Cổ Tự | Quan Âm Cổ Tự",
		"Đầm Thị Tường",
		"Khu tưởng niệm Chủ tịch Hồ Chí Minh Cà Mau",
		"Quảng trường Phan Ngọc Hiển",
		"Vườn cò Tư Sự | VƯỜN CÒ TƯ SỰ",
		"Bảo tàng tỉnh Cà Mau",
		"Khu du lịch sinh thái Sông Trẹm",
	],
	"Châu Đốc": [
		"Miếu Bà Chúa Xứ Núi Sam | Miếu Bà Chúa Xứ",
		"Rừng tràm Trà Sư",
		"Núi Sam",
		"Chùa Tây An",
		"Lăng Thoại Ngọc Hầu",
		"Chùa Hang Châu Đốc | Chùa Phước Điền",
		"Núi Cấm | Khu du lịch Núi Cấm",
		"Hồ Tà Pạ",
		"Chợ Châu Đốc",
		"Làng nổi Châu Đốc | Ngã ba sông Châu Đốc",
		"Thánh đường Mubarak",
		"Chùa Huỳnh Đạo",
		"Hồ Ô Thum",
		"Cánh đồng thốt nốt Tà Pạ | Đồi Tà Pạ",
		"Hồ Soài So | Hô Soài So",
		"Công viên 30 Tháng 4 Châu Đốc",
	],
	"Hà Tiên": [
		"Bãi biển Mũi Nai | Mũi Nai",
		"Thạch Động | Chùa Thạch Động | Thạch Động Thôn Vân",
		"Núi Đá Dựng",
		"Quần đảo Hải Tặc | Hòn Đốc",
		"Lăng Mạc Cửu",
		"Chùa Hang Hà Tiên | Chùa Hải Sơn",
		"Hòn Phụ Tử",
		"Đầm Đông Hồ",
		"Chùa Phù Dung | Phù Dung Cổ Tự",
		"Chợ đêm Hà Tiên",
		"Chùa Tam Bảo",
		"Núi Bình San",
		"Bãi Dương",
		"Bãi Bàng Hà Tiên",
	],
	"Tây Ninh": [
		"Núi Bà Đen | Khu du lịch quốc gia Núi Bà Đen | Sun World Ba Den Mountain",
		"Tòa Thánh Tây Ninh | Tòa Thánh Cao Đài Tây Ninh",
		"Hồ Dầu Tiếng",
		"Chùa Gò Kén | Thiền Lâm Cổ Tự",
		"Thung lũng Ma Thiên Lãnh | Ma Thiên Lãnh",
		"Vườn quốc gia Lò Gò - Xa Mát",
		"Tháp cổ Bình Thạnh",
		"Khu du lịch Long Điền Sơn",
		"Trung ương Cục miền Nam | Căn cứ Trung ương Cục miền Nam | Khu di tích Trung ương Cục miền Nam",
		"Chùa Bà Đen | Linh Sơn Tiên Thạch Tự",
		"Chợ Long Hoa",
		"Bảo tàng tỉnh Tây Ninh",
	],
	"Lào Cai": [
		"Đền Mẫu Lào Cai | Đền Mẫu",
		"Đền Thượng Lào Cai | Đền Thượng",
		"Cửa khẩu Quốc tế Lào Cai | Cầu Hồ Kiều",
		"Chợ Cốc Lếu",
		"Công viên Nhạc Sơn | Hồ Nhạc Sơn",
		"Bảo tàng tỉnh Lào Cai",
		"Chùa Tân Bảo | Chùa Tân Băo",
		"Phố đi bộ Lào Cai",
		"Công viên Thủy Hoa | Công viên Thuỷ Hoa",
		"Quảng trường Ga Lào Cai",
		"Quảng trường Trung tâm tỉnh Lào Cai | Quảng trường Trung Tâm tỉnh Lào Cai",
		"Đền Quan Lào Cai | Đền Quan, Phố Mới, Lào Cai",
		"Chợ du lịch Lào Cai",
	],
	"Y Tý": [
		"Công viên Choản Thèn | Công viên Choản Thèn, Y Tý",
		"Đỉnh Lảo Thẩn | Lảo Thẩn | Lảo Thẩn 2860m - Nóc nhà Y Tý",
		"Núi Nhìu Cồ San | Nhìu Cồ San, Lào Cai - 2965m",
		"Cầu Thiên Sinh",
		"Chợ phiên Y Tý",
		"Thung lũng Thề Pả",
		"Rừng già Y Tý",
		"Bản Lao Chải Y Tý",
		"Núi Chung Nhía Vũ",
	],
	"Bắc Hà": [
		"Chợ phiên Bắc Hà | Chợ Bắc Hà",
		"Dinh Hoàng A Tưởng",
		"Thung lũng hoa Bắc Hà",
		"Đền Bắc Hà",
		"Chợ phiên Cán Cấu",
		"Động Tiên Bắc Hà | Hang Tiên Bắc Hà",
		"Cổng Trời Bắc Hà",
		"Bản Phố Bắc Hà",
		"Chợ phiên Cốc Ly | Cầu Cốc Ly",
		"Núi Ba Mẹ Con",
	],
	"Lai Châu": [
		"Quảng trường Nhân dân Lai Châu | Quảng trường Nhân Dân",
		"Động Pu Sam Cáp",
		"Thác Tác Tình",
		"Bản Sin Suối Hồ",
		"Chợ phiên San Thàng",
		"Đỉnh Pu Ta Leng | Núi Pu Ta Leng",
		"Đỉnh Bạch Mộc Lương Tử | Núi Ky Quan San | Kỳ Quan San - Bạch Mộc Lương Tử, Lào Cai - 3046M",
		"Đỉnh Tả Liên Sơn | Núi Tả Liên Sơn",
		"Cao nguyên Sìn Hồ | Hồ Sìn Hồ",
		"Đồi chè Tân Uyên",
		"Bảo tàng dân tộc tỉnh Lai Châu | Bảo tàng tỉnh Lai Châu",
		"Công viên Hồ Thủy Sơn | Hồ Thuỷ Sơn",
		"Chùa Linh Sơn Lai Châu | Chùa Linh Sơn",
		"Chùa Linh Ứng Lai Châu | Chùa Linh Ứng",
		"Đền Nàng Han",
	],
	"Điện Biên Phủ": [
		"Đồi A1 | Di tích Đồi A1",
		"Hầm Đờ Cát | Khu Di Tích Hầm Đờ Cát",
		"Bảo tàng Chiến thắng Điện Biên Phủ | Dien Bien Phu War Museum",
		"Tượng đài Chiến thắng Điện Biên Phủ | Đồi D1",
		"Cầu Mường Thanh",
		"Sở Chỉ huy Chiến dịch Điện Biên Phủ Mường Phăng | Tượng Đài Di Tích Mường Phăng",
		"Hồ Pá Khoang",
		"Đồi Him Lam | Nghĩa trang liệt sĩ Him Lam",
		"Đồi Độc Lập | Khuôn viên Di Tích Đồi Độc Lập",
		"Nghĩa trang Liệt sĩ Quốc gia A1",
		"Đèo Pha Đin",
		"Đền thờ Liệt sĩ tại Chiến trường Điện Biên Phủ | Đồi F",
		"Suối khoáng nóng U Va | U VA hot spring exact location here 20k entrance",
		"Chùa Linh Quang Điện Biên",
		"Chùa Linh Sơn Điện Biên",
	],
	"Sơn La": [
		"Nhà tù Sơn La | Di tích Nhà tù Sơn La | Son La Prison",
		"Bảo tàng tỉnh Sơn La | Bảo Tàng Tỉnh Sơn La",
		"Thủy điện Sơn La | Vườn Hoa Bảo Tàng Thủy Điện Sơn La",
		"Quảng trường Tây Bắc",
		"Suối nước nóng Bản Mòng | Suối Nước Nóng Bản Mòng Tp Sơn La",
		"Đèo Pha Đin Sơn La",
		"Đồi thông Chiềng Đi",
		"Hồ Tiền Phong",
		"Chùa Trúc Lâm Hưng Quốc",
		"Công viên 26-10",
		"Hồ Tuổi Trẻ",
		"Hang Thẩm Tét Toóng",
	],
	"Tà Xùa": [
		"Sống lưng khủng long Tà Xùa | Sống lưng khủng long Háng Đồng",
		"Cây cô đơn Tà Xùa",
		"Mỏm cá heo Tà Xùa",
		"Thác Háng Đề Chơ",
		"Đỉnh Tà Xùa | Núi Phu Sa Phìn | Tà Xùa, Yên Bái - 2865m",
		"Thảo nguyên Tà Xùa",
		"Hồ Phiêng Ban",
		"Rừng nguyên sinh Tà Xùa",
	],
	"Mù Cang Chải": [
		"Đồi Mâm Xôi | Mam xoi",
		"Đèo Khau Phạ",
		"Đồi Móng Ngựa | Móng ngựa Lao Chải",
		"Ruộng bậc thang La Pán Tẩn | Ruộng bậc thang Mù Cang Chải",
		"Rừng trúc Mù Cang Chải | Rừng trúc Púng Luông",
		"Thác Pú Nhu",
		"Thác Mơ Mù Cang Chải",
		"Bản Lìm Mông | Thung lũng Lìm Mông",
		"Đỉnh Lùng Cúng | Núi Lùng Cúng",
		"Ruộng bậc thang Chế Cu Nha",
		"Ruộng bậc thang Dế Xu Phình",
		"Đỉnh Pú Luông | Núi Pú Luông",
	],
	"Yên Bái": [
		"Hồ Thác Bà",
		"Suối Giàng | Rừng chè Shan tuyết cổ thụ Suối Giàng",
		"Đền Đông Cuông | Đền Mẫu Đông Cuông",
		"Đền Mẫu Thác Bà",
		"Thác Pú Nhu Yên Bái",
		"Hồ Chóp Dù",
		"Quảng trường 19 Tháng 8 Yên Bái | Quảng trường 19/8",
		"Bảo tàng tỉnh Yên Bái",
		"Khu di tích Nguyễn Thái Học | Khu Di Tích Lịch Sử Nguyễn Thái Học",
		"Công viên Yên Hòa",
		"Động Thủy Tiên",
		"Chùa Ngọc Am | Chùa Ngọc Am -TP Yên Bái",
		"Cánh đồng Mường Lò",
		"Đền Tuần Quán",
	],
	"Tuyên Quang": [
		"Khu di tích Tân Trào | Đình Tân Trào | Bảo tàng Tân Trào-ATK",
		"Cây đa Tân Trào",
		"Lán Nà Nưa",
		"Đình Hồng Thái",
		"Suối khoáng Mỹ Lâm | BQL Suối khoáng Mỹ Lâm, Tuyên Quang",
		"Quảng trường Nguyễn Tất Thành",
		"Đền Hạ Tuyên Quang | Đền Hạ - Đền Mẫu Tam Cờ",
		"Đền Mẫu Thượng",
		"Thành nhà Mạc Tuyên Quang",
		"Bảo tàng tỉnh Tuyên Quang",
		"Thiền viện Trúc Lâm Chính Pháp | Thiền viện Trúc Lâm Chính Pháp Tuyên Quang",
		"Cầu Tình Húc",
		"Chùa An Vinh",
		"Núi Dùm",
	],
	"Na Hang": [
		"Hồ sinh thái Na Hang | Hồ Nà Hang | Hồ Na Hang",
		"Thác Khuổi Nhi",
		"Thác Mơ Na Hang",
		"Đền Pác Tạ",
		"Núi Pác Tạ",
		"Cọc Vài Phạ",
		"Thác Khuổi Súng",
		"Hồ Bản Cài",
		"Quảng trường Na Hang",
		"Thác Nậm Me",
	],
	"Ba Bể": [
		"Hồ Ba Bể",
		"Vườn quốc gia Ba Bể",
		"Động Hua Mạ | Hua Ma Cave | Dong Hua Ma",
		"Động Puông | Puong Cave",
		"Thác Đầu Đẳng | Dau Dang",
		"Ao Tiên | Ao tiên",
		"Đảo Bà Góa",
		"Đền An Mạ | An Mạ",
		"Thác Bạc Bản Vàng | Silk Waterfall",
		"Động Nàng Tiên",
		"Núi Phja Oắc | Vườn quốc gia Phia Oắc",
	],
	"Thái Nguyên": [
		"Hồ Núi Cốc",
		"Đồi chè Tân Cương",
		"Bảo tàng Văn hóa các Dân tộc Việt Nam",
		"Khu di tích ATK Định Hóa",
		"Hang Phượng Hoàng | Suối Mỏ Gà",
		"Hồ Ghềnh Chè",
		"Đền Đuổm",
		"Chùa Hang Thái Nguyên | Chùa Kim Sơn",
		"Quảng trường Võ Nguyên Giáp",
		"Hồ Suối Lạnh",
		"Thác Khuôn Tát",
		"Chùa Phù Liễn",
		"Động Linh Sơn | Di Tích Quốc Gia Động - Chùa Linh Sơn",
		"Hồ Vai Miếu",
		"Thác Mưa Rơi",
	],
	"Lạng Sơn": [
		"Động Tam Thanh",
		"Động Nhị Thanh",
		"Núi Tô Thị | Thành nhà Mạc Lạng Sơn",
		"Đỉnh Mẫu Sơn | Núi Mẫu Sơn",
		"Ải Chi Lăng | Khu di tích Chi Lăng",
		"Chùa Thành | Diên Khánh Tự",
		"Chợ Đông Kinh",
		"Chợ đêm Kỳ Lừa | Chợ Kỳ Lừa",
		"Đền Kỳ Cùng",
		"Đền Mẫu Đồng Đăng",
		"Cửa khẩu Hữu Nghị | Cửa khẩu Quốc tế Hữu Nghị",
		"Bảo tàng tỉnh Lạng Sơn",
		"Thung lũng Bắc Sơn",
		"Phố đi bộ Kỳ Lừa",
	],
	"Bình Liêu": [
		"Sống lưng khủng long Bình Liêu | Mốc 1305",
		"Thác Khe Vằn",
		"Đỉnh Cao Xiêm | Núi Cao Xiêm",
		"Mốc 1297 Bình Liêu",
		"Đỉnh Cao Ly",
		"Đình Lục Nà",
		"Chợ phiên Bình Liêu",
		"Thác Sông Moóc",
	],
	"Móng Cái": [
		"Mũi Sa Vĩ | Cụm Thông tin Cổ động biên giới Sa Vĩ",
		"Bãi biển Trà Cổ | Bãi Trà Cổ",
		"Nhà thờ Trà Cổ",
		"Đình Trà Cổ",
		"Đảo Vĩnh Thực | Hải đăng Vĩnh Thực",
		"Cửa khẩu Quốc tế Móng Cái | Cầu Bắc Luân",
		"Chợ Trung tâm Móng Cái | Chợ Trung Tâm Móng Cái",
		"Chợ đêm Móng Cái | Phố đi bộ Trần Phú Móng Cái | Phố Đi Bộ Hoà Lạc",
		"Đền Xã Tắc",
		"Mũi Ngọc",
		"Bãi Đá Đen",
		"Cầu Ka Long",
		"Khu tưởng niệm Liệt sĩ Pò Hèn",
		"Quảng trường Hòa Bình | Quảng trường Hoà Bình",
	],
	"Cô Tô": [
		"Đảo Cô Tô",
		"Đảo Cô Tô Con",
		"Bãi đá Cầu Mỵ | Bãi đá Móng Rồng",
		"Bãi biển Hồng Vàn",
		"Bãi biển Vàn Chảy",
		"Hải đăng Cô Tô",
		"Con đường Tình Yêu Cô Tô",
		"Bãi biển Tình Yêu | Bãi tắm Tình Yêu",
		"Đảo Thanh Lân | Đảo Thanh Lân _Viên Ngọc Ẩn",
		"Bãi tắm Bắc Vàn | Bãi Tắm Bắc Vàn Bai Tam Bac Van",
		"Chùa Trúc Lâm Cô Tô",
		"Khu lưu niệm Chủ tịch Hồ Chí Minh trên đảo Cô Tô",
	],
	"Vân Đồn": [
		"Đảo Quan Lạn",
		"Đảo Minh Châu | Bãi biển Minh Châu",
		"Chùa Cái Bầu | Thiền viện Trúc Lâm Giác Tâm",
		"Bãi biển Sơn Hào",
		"Eo Gió Quan Lạn",
		"Bãi biển Quan Lạn",
		"Bãi Dài Vân Đồn",
		"Đảo Ngọc Vừng",
		"Đình Quan Lạn",
		"Vườn quốc gia Bái Tử Long",
		"Đảo Ba Mùn",
		"Bãi Robinson Quan Lạn",
		"Đền Cặp Tiên",
		"Cảng Cái Rồng",
	],
	"Bắc Giang": [
		"Chùa Vĩnh Nghiêm Bắc Giang | Chùa Vĩnh Nghiêm",
		"Khu du lịch tâm linh Tây Yên Tử | Tây Yên Tử",
		"Suối Mỡ | Khu du lịch sinh thái Suối Mỡ",
		"Chùa Bổ Đà",
		"Hồ Khuôn Thần",
		"Hồ Cấm Sơn",
		"Thành cổ Xương Giang | Khu di tích Chiến thắng Xương Giang",
		"Làng cổ Thổ Hà",
		"Cao nguyên Đồng Cao",
		"Rừng nguyên sinh Khe Rỗ",
		"Công viên Hoàng Hoa Thám",
		"Đền Xương Giang",
		"Bảo tàng tỉnh Bắc Giang",
		"Thiền viện Trúc Lâm Phượng Hoàng | Truc Lam Phuong Hoang Monastery",
	],
	"Bắc Ninh": [
		"Chùa Dâu",
		"Chùa Bút Tháp",
		"Đền Lý Bát Đế",
		"Chùa Phật Tích",
		"Đền Bà Chúa Kho",
		"Làng tranh dân gian Đông Hồ | Trung Tâm Bảo Tồn Tranh Dân Gian Đông Hồ | Làng tranh Đông Hồ",
		"Chùa Hàm Long",
		"Đình Đình Bảng",
		"Lăng Kinh Dương Vương",
		"Văn Miếu Bắc Ninh",
		"Thành cổ Bắc Ninh",
		"Chùa Tiêu | Tiêu Sơn Tự",
		"Bảo tàng Bắc Ninh",
		"Công viên Nguyễn Văn Cừ",
		"Nhà thờ Chính tòa Bắc Ninh",
	],
	"Phú Thọ": [
		"Đền Hùng | Khu di tích lịch sử Đền Hùng",
		"Đồi chè Long Cốc",
		"Vườn quốc gia Xuân Sơn",
		"Suối khoáng nóng Thanh Thủy",
		"Đầm Ao Châu",
		"Đền Mẫu Âu Cơ",
		"Công viên Văn Lang | Hồ Công viên Văn Lang",
		"Đình Hùng Lô | Làng cổ Hùng Lô",
		"Bảo tàng Hùng Vương",
		"Đền Lăng Sương",
		"Đầm Vân Hội",
		"Chùa Bảo Ngạn",
		"Quảng trường Hùng Vương",
		"Thác Mây Phú Thọ",
	],
	"Ba Vì": [
		"Vườn quốc gia Ba Vì",
		"Nhà thờ đổ Ba Vì",
		"Khu du lịch Ao Vua",
		"Khu du lịch Khoang Xanh - Suối Tiên | Khoang Xanh Suối Tiên",
		"Thiên Sơn - Suối Ngà | Thiên Sơn Suối Ngà",
		"Làng Văn hóa - Du lịch các Dân tộc Việt Nam",
		"Đền Thượng Ba Vì | Đỉnh Tản Viên",
		"Đền thờ Bác Hồ Ba Vì | Đỉnh Vua",
		"Hồ Suối Hai",
		"Hồ Tiên Sa",
		"Khu di tích K9 Đá Chông",
		"Vườn xương rồng Ba Vì | Nhà kính xương rồng",
		"Đồi thông Ba Vì",
		"Khu du lịch Đầm Long",
	],
	"Hòa Bình": [
		"Thủy điện Hòa Bình | Đập thuỷ điện Hoà Bình | Nhà máy Thủy điện Hòa Bình",
		"Hồ Hòa Bình",
		"Đền Chúa Thác Bờ | Đền Bờ",
		"Động Thác Bờ",
		"Suối khoáng nóng Kim Bôi",
		"Động Đá Bạc",
		"Công viên Di sản các Nhà khoa học Việt Nam | Meddom Park",
		"Chùa Tiên Lạc Thủy",
		"Lũng Vân",
		"Bảo tàng Không gian Văn hóa Mường",
		"Thác Thăng Thiên",
		"Tượng đài Bác Hồ Hòa Bình",
		"Hồ Đầm Bài",
		"Động Hoa Tiên",
	],
	"Hải Dương": [
		"Khu di tích Côn Sơn - Kiếp Bạc | Chùa Côn Sơn",
		"Đền Kiếp Bạc",
		"Đảo Cò Chi Lăng Nam | Đảo Cò",
		"Văn Miếu Mao Điền",
		"Đền Chu Văn An | Đền thờ thầy giáo Chu Văn An",
		"Động Kính Chủ",
		"Chùa Thanh Mai",
		"Đền Cao An Phụ | Đền An Phụ",
		"Đền Tranh | Đền Quan Lớn Tuần Tranh",
		"Làng gốm Chu Đậu",
		"Công viên Bạch Đằng Hải Dương | Công viên Bạch Đằng",
		"Bảo tàng tỉnh Hải Dương",
		"Đền Bia",
		"Chùa Giám | Nghiêm Quang Tự",
	],
	"Hưng Yên": [
		"Phố Hiến | Khu di tích quốc gia đặc biệt Phố Hiến",
		"Văn Miếu Xích Đằng",
		"Chùa Chuông",
		"Chùa Nôm | Làng Nôm",
		"Đền Chử Đồng Tử - Tiên Dung | Đền Đa Hòa",
		"Đền Dạ Trạch",
		"Hồ Bán Nguyệt Hưng Yên | Hồ Bán Nguyệt",
		"Chùa Hiến",
		"Đông Đô Quảng Hội | Đình Hiến",
		"Làng hương Cao Thôn",
		"Công viên Hồ Thiên Nga Ecopark | Công viên Mùa Hạ Ecopark",
		"Bảo tàng tỉnh Hưng Yên",
	],
	"Hà Nam": [
		"Chùa Tam Chúc | Khu du lịch Tam Chúc",
		"Chùa Địa Tạng Phi Lai | Địa Tạng Phi Lai Tự - Thanh Liêm - Hà Nam | Chùa Đùng",
		"Chùa Cây Thị | Chùa Âm - Đền Cây Thị",
		"Chùa Phật Quang Hà Nam | Chùa Phật Quang",
		"Đền Trúc | Ngũ Động Thi Sơn",
		"Đền Trần Thương",
		"Đền Lảnh Giang",
		"Nhà Bá Kiến | Làng Vũ Đại",
		"Chùa Long Đọi Sơn | Chùa Đọi",
		"Kẽm Trống",
		"Làng trống Đọi Tam | Trống Đọi Tam làng nghề truyền thống",
		"Bát Cảnh Sơn",
	],
	"Nam Định": [
		"Đền Trần Nam Định | Khu di tích Đền Trần",
		"Phủ Dầy | Phủ Tiên Hương",
		"Chùa Phổ Minh | Chùa Tháp Phổ Minh | Tháp Phổ Minh",
		"Nhà thờ đổ Hải Lý | Nhà thờ đổ Xương Điền",
		"Vườn quốc gia Xuân Thủy",
		"Bãi biển Thịnh Long",
		"Bãi biển Quất Lâm | Bãi Tắm Quất Lâm",
		"Vương cung thánh đường Phú Nhai | Nhà thờ Phú Nhai",
		"Bảo tàng Nam Định",
		"Chùa Cổ Lễ",
		"Cột cờ Nam Định",
		"Hồ Vị Xuyên",
		"Chùa Keo Hành Thiện",
		"Nhà thờ Hưng Nghĩa",
		"Cầu ngói Chợ Lương",
	],
	"Thái Bình": [
		"Chùa Keo Thái Bình | Chùa Keo",
		"Biển Vô Cực Thái Bình | Bãi biển Quang Lang",
		"Cồn Vành | Bãi biển Cồn Vành",
		"Cồn Đen | Khu du lịch sinh thái Cồn Đen",
		"Bãi biển Đồng Châu",
		"Đền Trần Thái Bình | Khu di tích Đền Trần",
		"Đền Đồng Bằng",
		"Đền Tiên La",
		"Nhà thờ Bác Trạch | Đền Thánh Kính Lòng Chúa Thương Xót Bác Trạch - Giáo Phận Thái Bình",
		"Nhà thờ Chính tòa Thái Bình",
		"Công viên Kỳ Bá",
		"Làng chạm bạc Đồng Xâm",
		"Đền A Sào",
	],
	"Thanh Hóa": [
		"Thành nhà Hồ",
		"Khu di tích Lam Kinh",
		"Suối cá thần Cẩm Lương",
		"Vườn quốc gia Bến En",
		"Bãi biển Hải Tiến",
		"Bãi biển Hải Hòa",
		"Cầu Hàm Rồng",
		"Động Tiên Sơn Hàm Rồng | Động Tiên Sơn",
		"Thác Mây Thanh Hóa | Thác Mây",
		"Hòn Trống Mái Sầm Sơn | Công Viên Hòn Trống Mái",
		"Đền Bà Triệu",
		"Đền Sòng Sơn | Đền Cô Chín Sòng Sơn Thanh Hoá",
		"Đảo Hòn Mê",
		"Bảo tàng tỉnh Thanh Hóa",
		"Công viên Hội An Thanh Hóa",
		"Quảng trường Lam Sơn | Lam Son Square",
	],
	"Sầm Sơn": [
		"Bãi biển Sầm Sơn",
		"Đền Độc Cước",
		"Hòn Trống Mái Sầm Sơn | Công Viên Hòn Trống Mái | Hòn Trống Mái",
		"Đền Cô Tiên",
		"Núi Trường Lệ",
		"Đền Tô Hiến Thành | Đền Thờ Tô Hiến Thành",
		"Quảng trường Biển Sầm Sơn",
		"Công viên nước Sun World Sầm Sơn | Sun World Sam Son",
		"Chợ đêm Sầm Sơn",
		"Bãi tắm Vinh Sơn",
		"Đền Đề Lĩnh",
		"Chùa Khải Minh | Chùa Khải Minh - Sầm Sơn - Thanh Hoá",
	],
	"Pù Luông": [
		"Khu bảo tồn thiên nhiên Pù Luông",
		"Thác Hiêu | Hieu Waterfall (Thac Hieu)",
		"Hang Kho Mường | Kho Muong Cave | Bản Kho Mường",
		"Bản Đôn Pù Luông | Bản Đôn",
		"Đỉnh Pù Luông",
		"Chợ phiên Phố Đoàn",
		"Guồng nước Chiềng Lau | Suối Chàm",
		"Bản Son Bá Mười",
		"Bản Hiêu",
		"Hang Bó Muòi",
	],
	"Vinh": [
		"Bãi biển Cửa Lò",
		"Làng Sen Quê Bác | Khu di tích Kim Liên",
		"Đảo Lan Châu",
		"Đảo Hòn Ngư | Hòn Ngư | Đảo Ngư",
		"Quảng trường Hồ Chí Minh Vinh | Quảng trường Hồ Chí Minh",
		"Núi Quyết | Đền thờ Vua Quang Trung",
		"Thành cổ Vinh",
		"Công viên Trung tâm thành phố Vinh | Công viên Trung Tâm",
		"Bãi Lữ",
		"Chùa Cần Linh",
		"Đền Hồng Sơn",
		"Bảo tàng Xô Viết Nghệ Tĩnh | Xo Viet Nghe Tinh Museum",
		"Bảo tàng Nghệ An",
		"Cầu Cửa Hội",
		"Đền Cuông",
		"Chợ Vinh",
		"Phố đi bộ Vinh | Phố đi bộ Nguyễn Văn Cừ",
		"Hồ Goong",
	],
	"Hà Tĩnh": [
		"Bãi biển Thiên Cầm",
		"Ngã ba Đồng Lộc | Khu di tích Ngã ba Đồng Lộc",
		"Chùa Hương Tích Hà Tĩnh | Chùa Hương Tích",
		"Khu di tích Nguyễn Du",
		"Hồ Kẻ Gỗ",
		"Bãi biển Xuân Thành",
		"Vườn quốc gia Vũ Quang",
		"Bãi biển Kỳ Ninh",
		"Bãi biển Thạch Hải",
		"Đền Chợ Củi | Đền Ông Hoàng Mười",
		"Núi Hồng Lĩnh",
		"Bãi biển Xuân Hải | Bãi biển Lộc Hà",
		"Đèo Ngang Hà Tĩnh",
		"Thành cổ Hà Tĩnh",
		"Hồ Trại Tiểu",
	],
	"Quảng Trị": [
		"Thành cổ Quảng Trị",
		"Địa đạo Vịnh Mốc | Vinh Moc Tunnels",
		"Cầu Hiền Lương - Sông Bến Hải | Cầu Hiền Lương",
		"Nghĩa trang Liệt sĩ Quốc gia Trường Sơn | Nghĩa trang Liệt sĩ Trường Sơn",
		"Đảo Cồn Cỏ",
		"Bãi biển Cửa Tùng",
		"Bãi biển Cửa Việt",
		"Thánh địa La Vang | Vương cung thánh đường Đức Mẹ La Vang",
		"Nghĩa trang Liệt sĩ Quốc gia Đường 9",
		"Sân bay Tà Cơn | Di tích Sân bay Tà Cơn",
		"Mũi Trèo",
		"Thác Tà Puồng",
		"Bãi biển Mỹ Thủy",
		"Cầu Đakrông",
		"Chợ Đông Hà",
		"Công viên Fidel Castro",
	],
	"Quảng Ngãi": [
		"Bãi biển Mỹ Khê Quảng Ngãi | Bãi biển Mỹ Khê",
		"Khu chứng tích Sơn Mỹ | Bảo tàng Sơn Mỹ",
		"Núi Thiên Ấn | Chùa Thiên Ấn",
		"Bãi biển Sa Huỳnh",
		"Gành Yến | Làng Bích Họa Gành Yến - Bình Hải - Bình Sơn",
		"Mũi Ba Làng An",
		"Thác Trắng Minh Long | Trang Minh Long Waterfall",
		"Bãi biển Khe Hai",
		"Rừng dừa nước Tịnh Khê",
		"Núi Cà Đam",
		"Chùa Minh Đức | Khu văn hóa tâm linh Thiên Mã",
		"Thành cổ Châu Sa",
		"Bảo tàng Tổng hợp Quảng Ngãi",
		"Đồng muối Sa Huỳnh",
		"Bãi biển Dung Quất",
	],
	"Tam Kỳ": [
		"Làng bích họa Tam Thanh | Làng Bích Hoạ",
		"Bãi biển Tam Thanh",
		"Tượng đài Mẹ Việt Nam Anh hùng | Tượng đài Mẹ Thứ",
		"Hồ Phú Ninh",
		"Tháp Chiên Đàn",
		"Bãi biển Hạ Thanh",
		"Bãi biển Bàn Than | Ghềnh đá Bàn Than",
		"Hố Giang Thơm | Hố Giang Thơm , Tam Mỹ Tây , Núi Thành , Quảng Nôm",
		"Tháp Khương Mỹ",
		"Địa đạo Kỳ Anh",
		"Quảng trường 24 Tháng 3 Tam Kỳ | Quảng trường 24/3",
		"Làng cổ Lộc Yên | Làng Lộc Yên",
		"Bảo tàng Quảng Nam",
		"Vườn Cừa",
	],
	"Kon Tum": [
		"Nhà thờ Gỗ Kon Tum | Nhà thờ chính tòa Kon Tum",
		"Cầu treo Kon Klor",
		"Nhà rông Kon Klor",
		"Tòa Giám mục Kon Tum | Chủng Viện Thừa Sai Kon Tum",
		"Sông Đăk Bla | Cầu Đăk Bla",
		"Ngục Kon Tum | Di tích Ngục Kon Tum",
		"Chùa Bác Ái",
		"Bảo tàng tỉnh Kon Tum",
		"Chùa Huệ Chiếu",
		"Quảng trường 16/3",
		"Làng Kon K'Tu | Nhà thờ Kon K'Tu",
		"Hồ Đăk Rơ Wa",
		"Chợ Lớn Kon Tum",
	],
	"Đắk Nông": [
		"Hồ Tà Đùng | Vườn quốc gia Tà Đùng",
		"Thác Đray Sáp | Thác Dray Sáp Thượng",
		"Thác Liêng Nung",
		"Hệ thống hang động núi lửa Chư Bluk | Hang động Krông Nô",
		"Thác Lưu Ly",
		"Thác Trinh Nữ",
		"Thác Gia Long",
		"Hồ Ea Snô",
		"Hồ Tây Đắk Mil",
		"Thiền viện Trúc Lâm Đạo Nguyên",
		"Thác Đắk G'lun",
		"Khu bảo tồn thiên nhiên Nâm Nung",
		"Hồ Trung tâm Gia Nghĩa",
		"Thác Ba Tầng Đắk Nông",
	],
	"Bảo Lộc": [
		"Thác Đamb'ri | Khu du lịch Thác Đamb'ri | Thác Đam Bri",
		"Chùa Linh Quy Pháp Ấn",
		"Tu viện Bát Nhã",
		"Đồi chè Tâm Châu",
		"Hồ Đồng Nai Bảo Lộc | Hồ Bảo Lộc",
		"Chùa Trà Bảo Lộc | Chùa Trà",
		"Hồ Nam Phương",
		"Thác Tam Hợp",
		"Nhà thờ Thánh Mẫu Bảo Lộc | Giáo xứ Thánh Mẫu Bảo Lộc",
		"Chùa Di Đà",
		"Thác Dasara",
		"Núi Đại Bình",
		"Đồi chè Phước Lạc",
		"Nhà thờ Bảo Lộc",
		"Chùa Phước Huệ",
	],
	"Cam Ranh": [
		"Bãi Dài Cam Ranh | Bãi Dài",
		"Đảo Bình Hưng",
		"Đảo Bình Lập",
		"Chùa Ốc Từ Vân | Chùa Từ Vân",
		"Vịnh Cam Ranh",
		"Bãi Nước Ngọt Bình Hưng",
		"Khu du lịch Sao Biển",
		"Bãi Kinh Bình Hưng",
		"Bãi Chướng",
		"Hải đăng Hòn Chút",
		"Bãi Bình Châu",
		"Bãi biển Bình Tiên | Khu du lịch Bình Tiên",
		"Chùa Thanh Sơn",
		"Đảo Hòn Nội | Hòn Nội",
		"Quảng trường Cam Ranh",
		"Chùa Linh Sơn Cam Ranh",
	],
	"Phú Quý": [
		"Đảo Phú Quý",
		"Hòn Tranh",
		"Vịnh Triều Dương",
		"Bãi Nhỏ - Gành Hang | Gành Hang",
		"Hải đăng Phú Quý | Núi Cấm Phú Quý",
		"Chùa Linh Sơn Phú Quý | Núi Cao Cát",
		"Cột cờ chủ quyền Phú Quý",
		"Chùa Linh Quang",
		"Dốc Phượt Phú Quý",
		"Vạn An Thạnh | Dinh Thầy Nại",
		"Hồ cá Làng Dương",
		"Bờ kè Ngũ Phụng",
	],
	"Hồ Tràm": [
		"Bãi biển Hồ Tràm",
		"Bãi biển Hồ Cốc",
		"Suối khoáng nóng Bình Châu | Minera Hot Springs Binh Chau",
		"Cầu ngắm biển Hamptons Pier | Cầu ngắm biển Hồ Tràm",
		"Khu bảo tồn thiên nhiên Bình Châu - Phước Bửu",
		"Bãi biển Lộc An",
		"Bãi biển Phước Hải",
		"Núi Minh Đạm",
		"Dinh Cô Long Hải | Dinh Cô",
		"Bãi biển Long Hải",
		"Chợ hải sản Hồ Tràm",
		"Đèo Nước Ngọt",
		"Thiền viện Trúc Lâm Chân Nguyên | Chùa Khỉ Long Hải",
	],
	"Đồng Nai": [
		"Vườn quốc gia Cát Tiên | Vườn quốc gia Nam Cát Tiên",
		"Khu du lịch Bửu Long | Hồ Long Ẩn",
		"Khu du lịch Giang Điền | Thác Giang Điền",
		"Núi Chứa Chan | Chùa Gia Lào",
		"Hồ Trị An",
		"Thác Mai",
		"Khu du lịch Bò Cạp Vàng",
		"Văn Miếu Trấn Biên | Di tích Quốc gia Văn miếu Trấn Biên",
		"Khu du lịch Sơn Tiên | Công viên nước Vịnh Kỳ Diệu",
		"Công viên Suối Mơ | Suối Mơ",
		"Làng bưởi Tân Triều | Cù Lao Tân Triều",
		"Đảo Ó - Đảo Đồng Trường | Đảo Ó",
		"Thác Đá Hàn",
		"Khu du lịch Vườn Xoài",
		"Chùa Ông Biên Hòa | Chùa Ông - Thất Phủ Cổ Miếu | Thất Phủ Cổ Miếu",
		"Đá Ba Chồng",
	],
	"Bình Phước": [
		"Vườn quốc gia Bù Gia Mập",
		"Núi Bà Rá | Khu du lịch Núi Bà Rá",
		"Trảng cỏ Bù Lạch",
		"Hồ Suối Lam",
		"Thác Đứng | Dung Waterfall (Thac Dung)",
		"Sóc Bom Bo | Khu bảo tồn văn hóa dân tộc S'tiêng Sóc Bom Bo",
		"Thác Voi Bình Phước",
		"Hồ Thác Mơ",
		"Thác Đăk Mai",
		"Chùa Phật Quốc Vạn Thành",
		"Hồ Suối Giai",
		"Công viên The Destina",
		"Quảng trường 23 Tháng 3 Đồng Xoài",
	],
	"Bình Dương": [
		"Khu du lịch Đại Nam | Lạc Cảnh Đại Nam Văn Hiến",
		"Chùa Hội Khánh",
		"Chùa Bà Thiên Hậu Bình Dương | Miếu Bà Thiên Hậu",
		"Nhà thờ Chính tòa Phú Cường | Nhà thờ Chánh tòa Phú Cường",
		"Làng tre Phú An",
		"Hồ Dầu Tiếng Bình Dương",
		"Khu du lịch Thủy Châu",
		"Chùa Châu Thới | Núi Châu Thới",
		"Hồ Bình An",
		"Khu du lịch Dìn Ký Lái Thiêu | Vườn cây ăn trái Lái Thiêu",
		"Công viên Thành phố mới Bình Dương",
		"Chùa Tây Tạng",
		"Nhà cổ Trần Công Vàng",
		"Bảo tàng tỉnh Bình Dương",
	],
	"Long An": [
		"Làng nổi Tân Lập",
		"Khu bảo tồn đất ngập nước Láng Sen",
		"Công viên Kỳ Quan Thế Giới | Công viên 7 Kỳ Quan",
		"Nhà trăm cột Long An | Nhà trăm cột",
		"Khu du lịch Cánh Đồng Bất Tận",
		"Vườn thú Mỹ Quỳnh | Mỹ Quỳnh Safari",
		"Khu du lịch Happyland | Happyland Long An",
		"Chùa Tôn Thạnh",
		"Công viên Nước Rio",
		"Đồn Rạch Cát",
		"Khu di tích Vàm Nhựt Tảo | Khu di tích lịch sử Vàm Nhựt Tảo",
		"Bảo tàng tỉnh Long An",
		"Chùa Pháp Minh",
		"Khu du lịch Chavi Garden",
	],
	"Mỹ Tho": [
		"Chùa Vĩnh Tràng",
		"Cồn Thới Sơn | Cù lao Thới Sơn",
		"Trại rắn Đồng Tâm",
		"Biển Tân Thành | Bãi biển Tân Thành",
		"Chợ nổi Cái Bè",
		"Cù lao Tân Phong",
		"Thiền viện Trúc Lâm Chánh Giác",
		"Nhà thờ Chính tòa Mỹ Tho",
		"Cầu Rạch Miễu",
		"Làng cổ Đông Hòa Hiệp",
		"Khu di tích Rạch Gầm - Xoài Mút",
		"Công viên Lạc Hồng",
		"Giếng nước Mỹ Tho | Công viên Giếng Nước",
		"Bảo tàng Tiền Giang",
		"Chùa Bửu Lâm | Buu Lam Temple",
	],
	"Bến Tre": [
		"Cồn Phụng | Khu du lịch Cồn Phụng",
		"Cồn Quy",
		"Sân chim Vàm Hồ",
		"Khu du lịch Lan Vương",
		"Khu du lịch Làng Bè",
		"Cồn Phú Đa",
		"Làng hoa kiểng Chợ Lách | Cái Mơn",
		"Khu lăng mộ Nguyễn Đình Chiểu",
		"Chùa Tuyên Linh",
		"Chùa Vạn Phước",
		"Bãi biển Cồn Bửng",
		"Nhà cổ Hương Liêm",
		"Bảo tàng tỉnh Bến Tre",
		"Công viên Đồng Khởi",
		"Đình Phú Lễ",
	],
	"Vĩnh Long": [
		"Cù lao An Bình",
		"Chùa Phật Ngọc Xá Lợi Vĩnh Long | Chùa Phật Ngọc Xá Lợi",
		"Lò gạch Mang Thít | Vương quốc Đỏ Mang Thít",
		"Nhà cổ Cai Cường",
		"Khu du lịch Vinh Sang",
		"Văn Thánh Miếu Vĩnh Long",
		"Chùa Tiên Châu",
		"Cầu Mỹ Thuận",
		"Chợ nổi Trà Ôn",
		"Khu lưu niệm Thủ tướng Võ Văn Kiệt",
		"Chùa Phước Hậu",
		"Đình Long Thanh",
		"Bảo tàng Vĩnh Long",
		"Công viên Sông Tiền Vĩnh Long",
		"Chùa Ông Vĩnh Long | Thất Phủ Miếu",
	],
	"Trà Vinh": [
		"Ao Bà Om",
		"Chùa Âng",
		"Chùa Hang Trà Vinh | Chùa Hang",
		"Chùa Vàm Ray",
		"Chùa Nodol | Chùa Cò",
		"Bảo tàng Văn hóa Dân tộc Khmer",
		"Biển Ba Động",
		"Cù lao Tân Quy",
		"Thiền viện Trúc Lâm Trà Vinh",
		"Đền thờ Bác Hồ Trà Vinh",
		"Cù lao Long Trị",
		"Chùa Kompong Chray",
		"Chùa Samrong Ek",
		"Rừng đước Long Khánh",
	],
	"Đồng Tháp": [
		"Làng hoa Sa Đéc",
		"Vườn quốc gia Tràm Chim",
		"Khu du lịch sinh thái Gáo Giồng",
		"Khu di tích Xẻo Quýt | Xẻo Quýt",
		"Nhà cổ Huỳnh Thủy Lê",
		"Chùa Kiến An Cung | kiến an cung | Chùa Ông Quách",
		"Khu di tích Cụ Phó bảng Nguyễn Sinh Sắc | Lăng Cụ Phó bảng Nguyễn Sinh Sắc",
		"Chùa Lá Sen | Chùa Phước Kiển",
		"Đồng Sen Tháp Mười | Khu du lịch Đồng Sen Tháp Mười",
		"Chùa Kim Huê",
		"Vườn quýt hồng Lai Vung",
		"Làng chiếu Định Yên | Chợ Chiếu Định Yên",
		"Công viên Sa Đéc",
		"Bảo tàng tỉnh Đồng Tháp | Bảo tàng Đồng Tháp",
		"Quảng trường Văn Miếu Cao Lãnh | Quảng Trường Văn Miếu | Văn Miếu Cao Lãnh",
	],
	"Long Xuyên": [
		"Chợ nổi Long Xuyên",
		"Cù lao Ông Hổ | Khu lưu niệm Chủ tịch Tôn Đức Thắng",
		"Đình Mỹ Phước | Đình thần Mỹ Phước",
		"Nhà thờ Chính tòa Long Xuyên",
		"Chùa Ông Bắc | Ông Bắc Pagoda | Bắc Đế Miếu",
		"Bảo tàng An Giang",
		"Hồ Nguyễn Du",
		"Chùa Quảng Tế",
		"Công viên Mỹ Thới",
		"Quảng trường Trưng Nữ Vương",
		"Chợ đêm Long Xuyên",
		"Núi Sập | Hồ Ông Thoại",
	],
	"Rạch Giá": [
		"Cổng Tam Quan Rạch Giá | Cổng Tam Quan",
		"Đền thờ Nguyễn Trung Trực",
		"Chùa Tam Bảo Rạch Giá | Chùa Tam Bảo",
		"Khu đô thị lấn biển Rạch Giá | Quảng trường Trần Quang Khải",
		"Bảo tàng Kiên Giang | Bảo tàng tỉnh Kiên Giang",
		"Chùa Phật Lớn Rạch Giá | Chùa Phật Lớn",
		"Chùa Láng Cát | Công viên chùa Láng Cát",
		"Công viên Văn hóa An Hòa",
		"Bến tàu Rạch Giá | Bến tàu Rạch Giá đi Phú Quốc",
		"Chùa Quan Đế Rạch Giá",
		"Nhà thờ Chính tòa Rạch Giá",
		"Chợ Rạch Giá",
	],
	"Nam Du": [
		"Đảo Nam Du | Hòn Củ Tron",
		"Hòn Mấu",
		"Bãi Cây Mến",
		"Hòn Ngang",
		"Hòn Hai Bờ Đập | Hòn Bờ Đập",
		"Hải đăng Nam Du",
		"Hòn Dầu",
		"Bãi Ngự",
		"Bãi Đất Đỏ",
		"Hòn Nồm | Hòn Nồm Giữa",
		"Hòn Ông",
		"Bãi Chệt",
	],
	"Hòn Sơn": [
		"Đảo Hòn Sơn | Hòn Sơn | Hòn Rái",
		"Bãi Bàng Hòn Sơn | Bãi Bàng",
		"Đỉnh Ma Thiên Lãnh Hòn Sơn | Núi Ma Thiên Lãnh",
		"Bãi Xếp Hòn Sơn | Cây dừa nằm Hòn Sơn",
		"Bãi Bấc Hòn Sơn | Bãi Bắc Viewpoint",
		"Bãi Thiên Tuế",
		"Thác Nước Không Tên Hòn Sơn",
		"Miếu Bà Cố Chủ",
	],
	"Hậu Giang": [
		"Khu bảo tồn thiên nhiên Lung Ngọc Hoàng",
		"Chợ nổi Ngã Bảy | Chợ nổi Phụng Hiệp",
		"Công viên Giải trí Kittyd & Minnied | Kittyd & Minnied",
		"Công viên Xà No | Kênh xáng Xà No",
		"Rừng tràm Vị Thủy | Khu du lịch sinh thái Tây Đô",
		"Thiền viện Trúc Lâm Hậu Giang",
		"Đền thờ Bác Hồ Hậu Giang",
		"Khu du lịch sinh thái Mùa Xuân",
		"Công viên Chiến Thắng Vị Thanh | Công viên Chiến Thắng",
		"Chợ đêm Vị Thanh",
		"Cầu Xà No",
		"Chùa Quốc Thanh",
		"Hồ chứa nước ngọt Hậu Giang",
	],
	"Sóc Trăng": [
		"Chùa Dơi | Chùa Mahatup",
		"Chùa Chén Kiểu | Chùa Sà Lôn",
		"Chùa Som Rong | Chùa Bôtum Vong Sa Som Rong",
		"Chùa Đất Sét | Bửu Sơn Tự",
		"Chùa Kh'leang | Chùa Khleang",
		"Chùa Phật Học 2 | Chùa Quan Âm Linh Ứng",
		"Chợ nổi Ngã Năm",
		"Cồn Mỹ Phước",
		"Bảo tàng Khmer Sóc Trăng | Bảo tàng tỉnh Sóc Trăng",
		"Chùa La Hán",
		"Khu du lịch sinh thái Hồ Bể",
		"Công viên 30 Tháng 4 Sóc Trăng",
		"Chùa Ông Bổn Sóc Trăng | Hòa An Hội Quán",
		"Thiền viện Trúc Lâm Sóc Trăng",
	],
	"Bạc Liêu": [
		"Nhà Công tử Bạc Liêu",
		"Cánh đồng điện gió Bạc Liêu | Điện gió Bạc Liêu",
		"Quán Âm Phật Đài | Quán Âm Phật Đài - Mẹ Nam Hải - Bạc Liêu | Mẹ Nam Hải",
		"Chùa Xiêm Cán",
		"Khu lưu niệm Nghệ thuật Đờn ca Tài tử Nam Bộ và Nhạc sĩ Cao Văn Lầu",
		"Nhà hát Cao Văn Lầu | Nhà hát Ba Nón Lá",
		"Quảng trường Hùng Vương Bạc Liêu | Quảng trường Hùng Vương",
		"Vườn nhãn cổ Bạc Liêu",
		"Nhà thờ Tắc Sậy | Nhà thờ Cha Diệp",
		"Tháp cổ Vĩnh Hưng",
		"Vườn chim Bạc Liêu",
		"Chùa Ghositaram | Chùa Cái Giá Đầu (Ghôsitaram) | Chùa Cù Lao",
		"Chùa Hưng Thiện",
		"Thiền viện Trúc Lâm Bạc Liêu | Thiền Viện Trúc Lâm Bạc Liêu",
		"Đền thờ Bác Hồ Bạc Liêu | Đền thờ Bác Hồ - Bạc Liêu",
		"Cánh đồng muối Bạc Liêu",
	],
}

# Checked by hand: sights that the map data lacks or puts elsewhere, with their id and position in Wikidata (CC0, read 2026-12-26).
WIKIDATA: dict[str, dict[str, tuple[str, float, float]]] = {
	"TP HCM": {
		"Địa đạo Củ Chi": ("Q192721", 11.061, 106.526),
		"Phố đi bộ Bùi Viện": ("Q11334291", 10.76707, 106.69323),
		"Khu dự trữ sinh quyển Cần Giờ": ("Q5029050", 10.31, 106.74),
	},
	"Hà Nội": {
		"Thành Cổ Loa": ("Q798059", 21.11341, 105.87321),
		"Chùa Hương": ("Q7168306", 20.61833, 105.7475),
		"Làng cổ Đường Lâm": ("Q10840980", 21.15444, 105.47389),
	},
	"Đà Nẵng": {
		"Cầu Vàng": ("Q55954790", 15.99486, 107.99625),
		"Chùa Linh Ứng Bãi Bụt": ("Q18277260", 16.099, 108.277),
	},
	"Huế": {
		"Trường Quốc Học Huế": ("Q553740", 16.46004, 107.58078),
		"Đầm Lăng Cô": ("Q107717331", 16.24, 108.05972),
	},
	"Đà Lạt": {
		"Dinh I Đà Lạt": ("Q10755586", 11.94436, 108.46982),
	},
	"Phú Quốc": {
		"Hòn Gầm Ghì": ("Q32198249", 9.91139, 104.015),
	},
	"Hạ Long": {
		"Vịnh Bái Tử Long": ("Q10742189", 20.92194, 107.2375),
	},
	"Ninh Bình": {
		"Chùa Bái Đính": ("Q3360468", 20.27694, 105.86278),
		"Chùa Bích Động": ("Q10748377", 20.21806, 105.91444),
		"Hồ Đồng Chương": ("Q10772078", 20.22931, 105.79792),
	},
	"Sa Pa": {
		"Bản Tả Phìn": ("Q10831526", 22.39944, 103.8375),
	},
	"Buôn Ma Thuột": {
		"Làng Cà phê Trung Nguyên": ("Q10787424", 12.6909, 108.0447),
	},
	"Hà Giang": {
		"Đèo Mã Pí Lèng": ("Q6949928", 23.24, 105.4),
		"Bảo tàng tỉnh Hà Giang": ("Q111164669", 22.83126, 104.98397),
	},
	"Cát Bà": {
		"Làng cổ Việt Hải": ("Q10832834", 20.79222, 107.06861),
	},
	"Côn Đảo": {
		"Nghĩa trang Hàng Dương": ("Q5962923", 8.69444, 106.61389),
	},
	"Cà Mau": {
	},
	"Lai Châu": {
		"Bản Sin Suối Hồ": ("Q10819870", 22.53972, 103.52972),
	},
	"Điện Biên Phủ": {
		"Đèo Pha Đin": ("Q10840547", 21.5475, 103.55444),
	},
	"Sơn La": {
		"Đèo Pha Đin Sơn La": ("Q10840547", 21.5475, 103.55444),
	},
	"Lạng Sơn": {
		"Chợ đêm Kỳ Lừa": ("Q10748779", 21.86642, 106.78084),
	},
	"Vân Đồn": {
		"Đảo Quan Lạn": ("Q32039061", 20.8843, 107.51439),
	},
	"Phú Thọ": {
		"Đền Hùng": ("Q5964889", 21.36553, 105.32463),
		"Đầm Ao Châu": ("Q16481066", 21.57694, 105.01306),
	},
	"Hải Dương": {
		"Đảo Cò Chi Lăng Nam": ("Q10841347", 20.71444, 106.22722),
		"Văn Miếu Mao Điền": ("Q1532226", 20.935, 106.18611),
	},
	"Hưng Yên": {
		"Phố Hiến": ("Q10807145", 20.6409, 106.05692),
	},
	"Nam Định": {
		"Chùa Keo Hành Thiện": ("Q10748441", 20.34222, 106.32167),
		"Cầu ngói Chợ Lương": ("Q32286827", 20.22621, 106.27053),
		"Vương cung thánh đường Phú Nhai": ("Q10834009", 20.30765, 106.32985),
	},
	"Thanh Hóa": {
		"Khu di tích Lam Kinh": ("Q10784247", 19.92985, 105.40709),
		"Bãi biển Hải Hòa": ("Q5965378", 19.457, 105.809),
	},
	"Vinh": {
		"Làng Sen Quê Bác": ("Q6409093", 18.67402, 105.55443),
	},
	"Hà Tĩnh": {
		"Chùa Hương Tích Hà Tĩnh": ("Q10748432", 18.52833, 105.785),
	},
	"Quảng Trị": {
		"Thành cổ Quảng Trị": ("Q10825609", 16.75392, 107.18951),
	},
	"Quảng Ngãi": {
		"Bãi biển Sa Huỳnh": ("Q10812144", 14.66803, 109.06978),
	},
	"Bảo Lộc": {
		"Thác Đamb'ri": ("Q10825642", 11.64417, 107.74333),
	},
	"Cam Ranh": {
		"Đảo Bình Hưng": ("Q30921099", 11.77944, 109.21833),
	},
	"Hồ Tràm": {
		"Núi Minh Đạm": ("Q139907477", 10.41, 107.25917),
	},
	"Long An": {
		"Bảo tàng tỉnh Long An": ("Q109425809", 10.52858, 106.39411),
	},
	"Mỹ Tho": {
		"Nhà thờ Chính tòa Mỹ Tho": ("Q18460004", 10.36144, 106.36493),
		"Cầu Rạch Miễu": ("Q2684873", 10.337, 106.344),
	},
	"Đồng Tháp": {
		"Bảo tàng tỉnh Đồng Tháp": ("Q109378264", 10.45433, 105.63264),
	},
	"Long Xuyên": {
		"Nhà thờ Chính tòa Long Xuyên": ("Q16480532", 10.38161, 105.43963),
	},
	"Rạch Giá": {
		"Chùa Tam Bảo Rạch Giá": ("Q10748538", 10.00778, 105.08417),
	},
	"Bạc Liêu": {
		"Cánh đồng điện gió Bạc Liêu": ("Q10757741", 9.2212, 105.8009),
	},
}

# Nominatim category -> allowed types for genuine sights (never streets, shops, hotels, or admin areas).
_ALLOWED_NOMINATIM: dict[str, set[str]] = {
	"tourism": {"attraction", "museum", "viewpoint", "theme_park", "zoo", "aquarium", "artwork", "gallery", "picnic_site"},
	"historic": {
		"monument", "memorial", "castle", "fort", "citadel", "ruins", "archaeological_site", "tomb", "temple", "shrine",
		"tower", "city_gate", "battlefield", "palace", "building", "wayside_shrine", "heritage", "yes", "lighthouse",
		"milestone", "wreck", "bridge", "church", "monastery", "pagoda", "prison", "manor",
	},
	"natural": {
		"peak", "beach", "cave_entrance", "cliff", "dune", "sand", "bay", "cape", "peninsula", "islet", "island",
		"water", "spring", "hot_spring", "waterfall", "volcano", "ridge", "saddle", "valley", "gorge", "rock", "stone",
		"bare_rock", "arch", "wood", "wetland", "reef", "hill", "strait",
	},
	"water": {"lake", "reservoir", "lagoon", "pond"},
	"leisure": {"park", "garden", "nature_reserve", "water_park", "amusement_park", "recreation_ground", "common"},
	"amenity": {
		"place_of_worship", "marketplace", "theatre", "arts_centre", "monastery", "fountain", "planetarium",
		"grave_yard", "exhibition_centre",
	},
	"waterway": {"waterfall", "dam", "rapids", "river", "stream"},
	"man_made": {"lighthouse", "tower", "bridge", "pier", "observatory", "obelisk", "flagpole", "beacon", "grotto"},
	"building": {
		"temple", "church", "cathedral", "pagoda", "shrine", "mosque", "chapel", "museum", "religious", "monastery",
		"castle", "palace", "tower", "civic", "train_station", "pavilion", "ruins", "bridge", "gatehouse", "bunker",
	},
	"landuse": {"recreation_ground", "village_green", "forest", "cemetery", "religious", "reservoir", "basin", "salt_pond"},
	"boundary": {"national_park", "protected_area"},
	"place": {"island", "islet", "archipelago", "square"},
	"mountain_pass": {"yes"},
}
_WALKING_STREET_PREFIXES = ("pho di bo ", "pho co ", "pho tay ", "duong sach ", "con duong ")
_STATION_PREFIXES = ("ga ",)
_CABLE_PREFIXES = ("cap treo ",)

# Generic wrapper phrases that do not change what kind of sight a place is.
_WRAPPERS = (
	"khu di tich lich su quoc gia dac biet ",
	"khu di tich quoc gia dac biet ",
	"khu di tich lich su ",
	"khu di tich ",
	"di tich lich su ",
	"di tich ",
	"quan the di tich ",
	"quan the danh thang ",
	"danh thang ",
	"khu du lich sinh thai ",
	"khu du lich van hoa ",
	"khu du lich quoc gia ",
	"khu du lich tam linh ",
	"khu du lich ",
	"kdl ",
	"khu bao ton thien nhien ",
	"khu bao ton ",
	"khu sinh thai ",
	"khu luu niem ",
	"khu tuong niem ",
	"khu chung tich ",
	"vuon quoc gia ",
	"vqg ",
)
_SYNONYM_GROUPS = (
	("bai bien ", "bai tam ", "bai "),
	("nui ", "dinh nui ", "dinh "),
	("dao ", "hon ", "quan dao ", "cu lao "),
	("ban ", "lang "),
	("hang ", "dong "),
	("thac nuoc ", "thac "),
	("chua ", "thien vien ", "tu vien "),
	("den tho ", "den ", "mieu ", "dinh "),
	("cong vien van hoa ", "cong vien "),
	("cho phien ", "cho dem ", "cho "),
)
_ALL_TYPE_PREFIXES = tuple(sorted({p for g in _SYNONYM_GROUPS for p in g}, key=len, reverse=True))
_NON_SIGHT_WORDS = re.compile(
	r"\b(khach san|hotel|homestay|hostel|motel|resort|nha nghi|nha hang|restaurant|cafe|ca phe|coffee|tra sua"
	r"|cong ty|tnhh|cua hang|sieu thi|ngan hang|benh vien|tram y te|ubnd|uy ban|cong an|bai do xe|bai giu xe"
	r"|ben xe|cho thue xe|tour|travel|du thuyen|shop|bar|pub|karaoke|massage|spa|salon|gym|billiard|van phong)\b"
)
_SIGHT_BUILDING_WORDS = tuple(
	f"{w} "
	for w in (
		"chua", "nha tho", "den", "dinh", "mieu", "lang", "bao tang", "dinh doc lap", "buu dien", "nha hat",
		"thap", "cung", "dien", "hoi quan", "nha co", "nha tu", "nha cong tu", "nha rong", "cho", "dai noi",
		"van mieu", "thanh", "thien vien", "tu vien", "toa thanh", "vuong cung", "nha day", "lan", "cua khau",
	)
)


def _slug(town: str) -> str:
	return normalize_name(town).replace(" ", "-")


def _plain(text: str) -> str:
	return open_places_svc._plain(text)


_GENERIC_STRIPPED = {
	"bao tang tinh", "bao tang", "cong vien", "quang truong", "nha tho", "chua ong", "chua ba", "cho dem",
	"den tran", "den mau", "den tho bac ho",
}


def _strip_town(norm: str, town_norm: str) -> str:
	cut = norm.removesuffix(f" {town_norm}").strip()
	return cut if cut not in _GENERIC_STRIPPED and (len(cut.split()) >= 2 or len(cut) >= 5) else norm


def _strip_wrappers(norm: str) -> str:
	changed = True
	while changed:
		changed = False
		for prefix in _WRAPPERS:
			if norm.startswith(prefix) and len(norm.removeprefix(prefix)) >= 4:
				norm = norm.removeprefix(prefix).strip()
				changed = True
	return norm


def _type_group(norm: str) -> tuple[int | None, str]:
	for idx, group in enumerate(_SYNONYM_GROUPS):
		for prefix in group:
			if norm.startswith(prefix) and len(norm.removeprefix(prefix)) >= 3:
				return idx, norm.removeprefix(prefix).strip()
	return None, norm


def _has_non_sight_word(cand_norm: str, wanted_norm: str) -> bool:
	"""Reject hotels/restaurants/shops/parking unless the wanted sight itself uses that word."""
	for match in _NON_SIGHT_WORDS.finditer(cand_norm):
		if match.group(0) not in wanted_norm:
			return True
	return False


def _name_match_level(cand_raw: str, wanted_raw: str, town_norm: str) -> int:
	"""0 = no match, 1 = loose/synonym match, 2 = exact match on own name."""
	cand = _plain(cand_raw)
	wanted = _plain(wanted_raw)
	if not cand or not wanted:
		return 0
	if _has_non_sight_word(cand, wanted):
		return 0
	cand_s = _strip_town(cand, town_norm)
	want_s = _strip_town(wanted, town_norm)
	if cand == wanted or cand_s == want_s:
		return 2
	cand_w = _strip_wrappers(cand_s)
	want_w = _strip_wrappers(want_s)
	if cand_w == want_w:
		return 2
	# Allow synonymous or optional sight-type prefix (e.g. "Bãi biển Mỹ Khê" == "Bãi Mỹ Khê" == "Mỹ Khê"),
	# never conflicting sight types ("Hồ X" != "Chùa X").
	cg, cc = _type_group(cand_w)
	wg, wc = _type_group(want_w)
	if cc == wc and len(cc) >= 4 and (cg == wg or cg is None or wg is None):
		return 1
	# Whole-word containment only when wanted has >= 2 words and candidate does not append extra proper words.
	want_words = want_w.split()
	cand_words = cand_w.split()
	if len(want_words) >= 2 and len(cand_words) <= len(want_words) + 3:
		phrase = f" {want_w} "
		before, found, after = f" {cand_w} ".partition(phrase)
		if found and not after.strip():
			before_clean = before.strip()
			if not before_clean or _strip_wrappers(f"{before_clean} xxxx") == "xxxx":
				return 1
			# Allow adding a single matching sight prefix before core, e.g. "Bãi biển" before "Mỹ Khê".
			if any(f"{before_clean} " == p for p in _ALL_TYPE_PREFIXES) and wg is None:
				return 1
	return 0


def _is_sight_nominatim(item: dict, wanted_norm: str) -> bool:
	cat = (item.get("category") or "").lower()
	typ = (item.get("type") or "").lower()
	if cat in _ALLOWED_NOMINATIM and typ in _ALLOWED_NOMINATIM[cat]:
		return True
	if cat == "building" and typ == "yes":
		name_norm = f"{_plain(item.get('name') or '')} "
		return name_norm.startswith(_SIGHT_BUILDING_WORDS)
	if cat == "amenity" and typ == "post_office":
		return wanted_norm.startswith("buu dien ")
	if cat == "highway" and typ in {"pedestrian", "footway"}:
		return f"{wanted_norm} ".startswith(_WALKING_STREET_PREFIXES)
	if cat == "railway" and typ == "station":
		return f"{wanted_norm} ".startswith(_STATION_PREFIXES)
	if cat == "aerialway" and typ in {"station", "gondola", "cable_car"}:
		return f"{wanted_norm} ".startswith(_CABLE_PREFIXES)
	return False


def _nominatim_names(item: dict) -> list[str]:
	names: list[str] = []
	if item.get("name"):
		names.append(str(item["name"]))
	details = item.get("namedetails")
	if isinstance(details, dict):
		for key in ("name", "name:vi", "official_name", "official_name:vi", "alt_name", "alt_name:vi", "short_name", "old_name"):
			val = details.get(key)
			if val:
				for part in str(val).split(";"):
					if part.strip():
						names.append(part.strip())
	return names


class CachedNominatim(Nominatim):
	"""Reuses web_places.Nominatim (1 req/s, AI-Travel-Planner/1.0) with a disk cache."""

	def __init__(self, cache_path: Path = CACHE_PATH, gap: float = 1.1) -> None:
		super().__init__(gap=gap)
		self._client = httpx.Client(headers={"User-Agent": "AI-Travel-Planner/1.0"}, timeout=15)
		self._cache_path = cache_path
		self._cache: dict[str, list[dict]] = {}
		self._dirty = 0
		if cache_path.exists():
			self._cache = json.loads(cache_path.read_text(encoding="utf-8"))

	def search_sight(self, query: str, town: str, lat: float, lon: float, reach: float) -> list[dict]:
		key = f"{_slug(town)}|{query}"
		if key in self._cache:
			return self._cache[key]
		dlat = max(reach, 0.55)
		dlon = max(reach, 0.60)
		# bounded=1 + viewbox already restricts Nominatim to the town's area, so avoid appending town names
		# that differ from OSM's administrative hierarchy (e.g. "Hồ Tràm" or "Măng Đen").
		params = {
			"q": query,
			"format": "jsonv2",
			"addressdetails": 1,
			"namedetails": 1,
			"accept-language": "vi",
			"countrycodes": "vn",
			"bounded": 1,
			"viewbox": f"{lon - dlon:.4f},{lat + dlat:.4f},{lon + dlon:.4f},{lat - dlat:.4f}",
			"limit": 10,
		}
		items = self._fetch_strict(params)
		if items is not None:
			self._cache[key] = items
			self._dirty += 1
			if self._dirty >= 10:
				self.save()
			return items
		return []

	def _fetch_strict(self, params: dict) -> list[dict] | None:
		"""Returns None on transient network/HTTP errors so failed calls are not cached."""
		with Nominatim._lock:
			time.sleep(max(0.0, Nominatim._last + self._gap - time.monotonic()))
			try:
				response = self._client.get(_NOMINATIM, params=params)
				response.raise_for_status()
				data = response.json()
				return data if isinstance(data, list) else []
			except (httpx.HTTPError, ValueError) as exc:
				print(f"  [nominatim error] {params.get('q')}: {type(exc).__name__}", flush=True)
				return None
			finally:
				Nominatim._last = time.monotonic()

	def save(self) -> None:
		if not self._dirty:
			return
		self._cache_path.parent.mkdir(parents=True, exist_ok=True)
		self._cache_path.write_text(json.dumps(self._cache, ensure_ascii=False, indent=1), encoding="utf-8")
		self._dirty = 0


def _in_vn(lat: float, lon: float) -> bool:
	return VN_LAT[0] < lat < VN_LAT[1] and VN_LON[0] < lon < VN_LON[1]


def _pick_nominatim(
	items: list[dict], variant: str, town_norm: str, center: tuple[float, float]
) -> tuple[tuple[float, float] | None, str]:
	"""Validate Nominatim results: own name matches, is a sight, <= 60 km, unambiguous."""
	wanted_norm = _plain(variant)
	accepted: list[tuple[int, int, float, float, float]] = []
	saw_far = False
	for item in items:
		try:
			lat, lon = float(item["lat"]), float(item["lon"])
		except (KeyError, TypeError, ValueError):
			continue
		if not _in_vn(lat, lon):
			continue
		if not _is_sight_nominatim(item, wanted_norm):
			continue
		level = max((_name_match_level(raw, variant, town_norm) for raw in _nominatim_names(item)), default=0)
		if level == 0:
			continue
		if haversine_km(center, (lat, lon)) > MAX_KM:
			saw_far = True
			continue
		importance = float(item.get("importance") or 0.0)
		cat, typ = (item.get("category") or "").lower(), (item.get("type") or "").lower()
		# Prefer the actual feature (lake, reserve, park) over an auxiliary viewpoint/attraction pin.
		primary = 1 if (cat in {"water", "boundary", "natural"} or typ in {"nature_reserve", "national_park"}) else 0
		accepted.append((level, primary, importance, lat, lon))
	if not accepted:
		return None, "> 60 km" if saw_far else "not found"
	best_level = max(row[0] for row in accepted)
	top = [row for row in accepted if row[0] == best_level]
	if any(row[1] == 1 for row in top):
		top = [row for row in top if row[1] == 1]
	top.sort(key=lambda row: row[2], reverse=True)
	anchor = (top[0][3], top[0][4])
	if any(haversine_km(anchor, (lat, lon)) > AMBIGUOUS_KM for _, _, _, lat, lon in top):
		return None, "ambiguous"
	return anchor, "nominatim"


def _resolve_entry(
	entry: str,
	town: str,
	center: tuple[float, float],
	reach: float,
	nominatim: CachedNominatim | None,
) -> tuple[list | None, str]:
	variants = [part.strip() for part in entry.split("|") if part.strip()]
	display = variants[0]
	town_norm = normalize_name(town)

	# 1. Local open data first (OSM + Overture, never reading old *.famous.json.gz).
	for variant in variants:
		place = open_places_svc.find_open_place(variant, town, "sight", near=center, max_km=MAX_KM)
		if place is None:
			continue
		if not _in_vn(place.lat, place.lon):
			continue
		if haversine_km(center, (place.lat, place.lon)) > MAX_KM:
			continue
		if _has_non_sight_word(_plain(place.name), _plain(variant)):
			continue
		return [display, "sight", round(place.lat, 5), round(place.lon, 5), place.address[:120]], "open"

	# 2. Nominatim fallback (only when local open data did not know any variant).
	if nominatim is None:
		return None, "local-miss"
	reason = "not found"
	for variant in variants:
		items = nominatim.search_sight(variant, town, center[0], center[1], reach)
		point, why = _pick_nominatim(items, variant, town_norm, center)
		if point is not None:
			return [display, "sight", round(point[0], 5), round(point[1], 5), ""], "nominatim"
		if why != "not found":
			reason = why
	return None, reason


def main() -> None:
	args = [arg for arg in sys.argv[1:] if not arg.startswith("--")]
	local_only = "--local-only" in sys.argv[1:]
	unknown = set(args) - set(TOWNS)
	if unknown:
		sys.exit(f"not in TOWNS: {', '.join(sorted(unknown))}")
	missing_towns = set(TOWNS) - set(FAMOUS)
	if missing_towns:
		sys.exit(f"missing from FAMOUS: {', '.join(sorted(missing_towns))}")
	towns = args or list(TOWNS)

	# Resolve strictly from OSM and Overture so reruns never feed on previous *.famous.json.gz output.
	open_places_svc._SOURCES = ("osm", "overture")
	open_places_svc._towns.cache_clear()
	open_places_svc._load.cache_clear()

	nominatim = None if local_only else CachedNominatim()
	found_open = 0
	found_nom = 0
	found_wikidata = 0
	missing: list[tuple[str, str, str]] = []
	low_towns: list[tuple[str, int]] = []
	try:
		for town in towns:
			lat, lon, reach = TOWNS[town]
			center = (lat, lon)
			rows: list[list] = []
			seen_names: set[str] = set()
			seen_spots: list[tuple[float, float]] = []
			for entry in FAMOUS[town]:
				display = entry.split("|")[0].strip()
				if known := WIKIDATA.get(town, {}).get(display):
					row, source = [display, "sight", *known[1:], ""], "wikidata"
				else:
					row, source = _resolve_entry(entry, town, center, reach, nominatim)
				if row is None:
					missing.append((town, display, source))
					print(f"  MISS [{town}] {display} ({source})", flush=True)
					continue
				norm = normalize_name(row[0])
				spot = (row[2], row[3])
				if norm in seen_names or any(haversine_km(spot, other) < 0.015 for other in seen_spots):
					print(f"  DUP  [{town}] {display}", flush=True)
					continue
				seen_names.add(norm)
				seen_spots.append(spot)
				rows.append(row)
				if source == "wikidata":
					found_wikidata += 1
				elif source == "open":
					found_open += 1
				else:
					found_nom += 1
			if not local_only:
				write(town, "famous", rows)
			else:
				print(f"{town}: {len(rows)}/{len(FAMOUS[town])}", flush=True)
			if len(rows) < 6:
				low_towns.append((town, len(rows)))
	finally:
		if nominatim is not None:
			nominatim.save()

	total_found = found_open + found_nom + found_wikidata
	print(f"\nTOTAL found={total_found} (open={found_open}, nominatim={found_nom}, wikidata={found_wikidata}), missing={len(missing)}", flush=True)
	if low_towns:
		print("Towns with < 6 famous places:", ", ".join(f"{t} ({n})" for t, n in low_towns), flush=True)


if __name__ == "__main__":
	main()
