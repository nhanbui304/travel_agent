from travel_agent.models.place import Place
from travel_agent.models.travel_preferences import PACE_STOPS, TravelPreferences

CANDIDATE_CATEGORIES = ("sight", "food", "cafe")
MAX_CANDIDATES_PER_CATEGORY = 25

PACE_LABELS = {
	"relaxed": "đi chill, thong thả, nghỉ ngơi nhiều",
	"balanced": "vừa phải",
	"packed": "đi nhiều nơi, lịch dày",
}


def schedule_rules(preferences: TravelPreferences) -> str:
	"""Prompt lines for the user's pace and meal times."""
	low, high = PACE_STOPS[preferences.pace]
	breakfast, lunch, dinner = (t.strftime("%H:%M") for t in preferences.meal_times)
	return (
		f"   - Nhịp độ: {PACE_LABELS[preferences.pace]}. Mỗi ngày {low}-{high} điểm tham quan/"
		"trải nghiệm, chưa tính bữa ăn.\n"
		f"   - Mỗi ngày có 3 bữa ăn đúng giờ: ăn sáng {breakfast}, ăn trưa {lunch}, ăn tối {dinner}. "
		"Dòng bữa ăn bắt đầu bằng \"Ăn sáng\", \"Ăn trưa\" hoặc \"Ăn tối\" và gợi ý quán/món cụ thể."
	)


PLANNER_REQUEST = """
Bạn là chuyên gia lập lịch trình du lịch cho người Việt. Hãy viết ngắn gọn,
tự nhiên và chỉ trả về lịch trình cuối cùng.

Điểm đến: {destination}
Số ngày người dùng yêu cầu: {num_days} ngày
Kết quả nghiên cứu:
{research_results}

Quy tắc:
1. Viết bằng tiếng Việt và tạo chính xác {num_days} ngày, từ
   "### Ngày 1: ..." đến "### Ngày {num_days}: ...".
2. Nhịp độ và giờ ăn theo yêu cầu người dùng:
{schedule_rules}
3. Mỗi hoạt động là một dòng theo định dạng `HH:MM <hoạt động> | <tên địa điểm tìm được trên bản đồ>`,
   ví dụ "08:00 Tham quan Văn Miếu | Văn Miếu - Quốc Tử Giám" hoặc
   "12:00 Ăn trưa bún chả | Bún chả Hương Liên". Dùng giờ 24h, không viết SA/CH/AM/PM,
   không thêm nhãn viết hoa trước nội dung.
4. Gom địa điểm gần nhau, không lặp địa điểm, không tự thêm ngày về.
5. Chỉ dùng thông tin trong nghiên cứu nhưng phải diễn đạt lại bằng tiếng Việt tự nhiên;
   không chép lỗi chính tả, không dùng tiếng Anh/Pháp, không bịa dữ kiện.
6. Không tạo dòng riêng bắt đầu bằng "URL:", "Lưu ý:", "Ghi chú:" hoặc "Thời gian tự do".
   Nếu có nguồn, đặt `[Nguồn](URL)` ở cuối dòng hoạt động.
7. Chỉ trả về lịch trình, không giải thích, không tự phê bình, không viết "Sửa lại".
""".strip()


PLANNER_REPAIR_REQUEST = """
Hãy viết lại toàn bộ lịch trình bằng tiếng Việt vì kết quả trước thiếu ngày.
Điểm đến: {destination}
Số ngày bắt buộc: {num_days}
Các ngày còn thiếu: {missing_days}

Tạo chính xác các heading từ "### Ngày 1:" đến "### Ngày {num_days}:".
Nhịp độ và giờ ăn:
{schedule_rules}
Mỗi hoạt động viết theo định dạng `HH:MM <hoạt động> | <tên địa điểm tìm được trên bản đồ>`
(ví dụ "08:00 Tham quan Văn Miếu | Văn Miếu - Quốc Tử Giám") bằng tiếng Việt
tự nhiên. Không lặp địa điểm, không chép lỗi nguồn, không dùng tiếng Anh/Pháp, không tạo
dòng riêng bắt đầu bằng "URL:", "Lưu ý:" hoặc "Ghi chú:". Chỉ trả về lịch trình.

Nghiên cứu:
{research_results}
""".strip()


PLANNER_CLEANUP_REQUEST = """
Hãy biên tập lại lịch trình dưới đây, không thay đổi số ngày hoặc ý chính.

Bắt buộc:
- Chỉ dùng tiếng Việt tự nhiên, sửa lỗi chính tả và bỏ từ tiếng Anh/Pháp hoặc ký tự lạ.
- Dùng tên địa điểm, món ăn phổ biến và đúng chính tả; không tự bịa tên mới.
- Mỗi hoạt động nằm trên một dòng theo định dạng `HH:MM <hoạt động> | <tên địa điểm tìm được trên bản đồ>`
  (dùng giờ dạng 24h như "08:00" hoặc "14:30").
- Bỏ SA/CH/AM/PM, đổi sang giờ 24h tương ứng.
- Bỏ các dòng URL, Lưu ý, Ghi chú và link localhost.
- Giữ đúng các heading "### Ngày N: ..." và chỉ trả về lịch trình cuối cùng.
- Giữ nhịp độ và giờ ăn:
{schedule_rules}

Lịch trình cần biên tập:
{itinerary}
""".strip()


def format_candidate_places(
	candidates: list[Place],
	limit_per_category: int = MAX_CANDIDATES_PER_CATEGORY,
) -> str:
	"""Format catalog places as a compact list + selection instructions for the planner."""
	if not candidates:
		return ""

	lines: list[str] = []
	seen_categories: list[str] = list(CANDIDATE_CATEGORIES)
	for place in candidates:
		if place.category not in seen_categories:
			seen_categories.append(place.category)

	for category in seen_categories:
		cat_places = [place for place in candidates if place.category == category]
		if not cat_places:
			continue
		cat_places.sort(
			key=lambda place: (
				-place.mentions,
				-(place.rating if place.rating is not None else -1.0),
				-(place.reviews or 0),
			)
		)
		for place in cat_places[:limit_per_category]:
			rating_str = f"{place.rating:.1f}" if place.rating is not None else "—"
			reviews_str = str(place.reviews) if place.reviews is not None else "0"
			lines.append(
				f"- {place.name} | {place.category} | ⭐{rating_str} ({reviews_str}) | "
				f"nhắc {place.mentions} lần"
			)

	if not lines:
		return ""

	places_block = "\n".join(lines)
	return (
		"Danh sách địa điểm thực tế từ Google Maps:\n"
		f"{places_block}\n\n"
		"Quy tắc chọn địa điểm:\n"
		'- Chọn địa điểm từ danh sách trên và viết CHÍNH XÁC tên địa điểm như trong danh sách '
		'ở phần sau dấu " | ".\n'
		"- Ưu tiên địa điểm có đánh giá (⭐) cao và được nhắc nhiều lần.\n"
		"- Mỗi ngày chỉ được thêm tối đa 1 địa điểm ngoài danh sách này."
	)


def build_planner_prompt(
	destination: str,
	num_days: int,
	research_results: str,
	schedule_rules_text: str,
	candidates: list[Place] | None = None,
) -> str:
	prompt = PLANNER_REQUEST.format(
		destination=destination,
		num_days=num_days,
		research_results=research_results,
		schedule_rules=schedule_rules_text,
	)
	candidate_block = format_candidate_places(candidates or [])
	return f"{prompt}\n\n{candidate_block}" if candidate_block else prompt


def build_repair_prompt(
	destination: str,
	num_days: int,
	missing_days: str,
	research_results: str,
	schedule_rules_text: str,
	candidates: list[Place] | None = None,
) -> str:
	prompt = PLANNER_REPAIR_REQUEST.format(
		destination=destination,
		num_days=num_days,
		missing_days=missing_days,
		research_results=research_results,
		schedule_rules=schedule_rules_text,
	)
	candidate_block = format_candidate_places(candidates or [])
	return f"{prompt}\n\n{candidate_block}" if candidate_block else prompt
