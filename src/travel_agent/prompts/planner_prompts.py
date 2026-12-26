from travel_agent.models.travel_preferences import PACE_STOPS, TravelPreferences
from travel_agent.services.countries import VIETNAM, Country

CANDIDATE_CATEGORIES = ("sight", "food", "cafe")
MAX_CANDIDATES_PER_CATEGORY = 25

PACE_LABELS = {
	"relaxed": "đi chill, thong thả, nghỉ ngơi nhiều",
	"balanced": "vừa phải",
	"packed": "đi nhiều nơi, lịch dày",
}

PLANNER_DESCRIPTION = (
	"Bạn là chuyên gia lập lịch trình du lịch cho người Việt. "
	"Hãy tạo lịch trình hợp lý, gần nhau theo từng ngày và trả về đúng cấu trúc yêu cầu."
)

NIGHT_RULE = "Chợ đêm, phố đêm chỉ xếp từ 18:00 trở đi, tốt nhất là sau bữa tối; không bao giờ xếp vào buổi sáng hay buổi chiều."

FOOD_RULE = "Không dùng quán ăn làm điểm tham quan (visit); nếu ghé ăn vặt thì phải cách các bữa ăn và chỗ ăn khác ít nhất 2 tiếng."

_NEAR_ONLY = (
	"Không tự ý đưa điểm xa trung tâm (> 15 km) vào lịch trừ khi yêu cầu người dùng nêu rõ tên điểm đó; "
	"nếu có đi điểm xa, bữa ăn cùng buổi phải chọn ở cùng khu hoặc khu gần nhất với điểm xa đó."
)
_SPREAD_OUT = (
	"Ở đây các điểm hay nằm xa trung tâm (> 15 km), nên hãy xếp những điểm tham quan xa có trong danh sách, thay vì điền chỗ chung chung ở trung tâm. "
	"Gom các điểm xa cùng khu hoặc cùng hướng vào một ngày, mỗi ngày chỉ đi một hướng, bữa trưa chọn chỗ gần đó nhất. "
	"Không thêm điểm xa ngoài danh sách."
)


def far_rule(spread_out: bool) -> str:
	return _SPREAD_OUT if spread_out else _NEAR_ONLY


PLANNER_INSTRUCTIONS = [
	"Viết tiêu đề hoạt động tự nhiên bằng tiếng Việt, không dùng tiếng Anh, không dùng AM/PM/SA/CH (chỉ giờ 24h HH:MM).",
	"Tạo đúng số ngày yêu cầu, đánh số từ 1 đến hết.",
	"Mỗi ngày (trừ ngày bị giới hạn giờ vì chuyến bay) có đủ 3 bữa ăn (breakfast, lunch, dinner) đúng giờ người dùng chọn và số điểm tham quan (visit) nằm trong nhịp độ.",
	"Ưu tiên chọn địa điểm bằng place_ref từ danh sách ứng viên; không lặp địa điểm trong toàn chuyến đi.",
	"Nếu có ứng viên ghi bữa: sáng thì bữa sáng bắt buộc dùng ứng viên đó.",
	"Mỗi ngày chỉ đi trong một khu hoặc hai khu liền kề nhau; đặt tiêu đề ngày (title) theo tên khu vực tự nhiên (ví dụ: \"Bãi Trước và Bạch Dinh\"), KHÔNG ghi mã \"Khu A\", \"Khu B\" vào tiêu đề.",
]


def price_rule(country: Country) -> str:
	return (
		f"Ước tính price_min, price_max ({country.currency}/người, số nguyên) theo giá thực tế hiện nay ở {country.name}: "
		"quán ăn/cà phê là 1 bữa thông thường, điểm tham quan (visit) là vé vào cổng người lớn; "
		"chỉ đặt 0/0 cho nơi chắc chắn miễn phí (bãi biển, quảng trường, công viên công cộng); "
		"không chắc thì để null, nhất là bảo tàng, di tích, khu du lịch; quán ăn/cà phê không bao giờ là 0; "
		"không tự bịa giá."
	)


def schedule_rules(preferences: TravelPreferences) -> str:
	"""Prompt lines for the user's pace and meal times."""
	low, high = PACE_STOPS[preferences.pace]
	breakfast, lunch, dinner = (t.strftime("%H:%M") for t in preferences.meal_times)
	return (
		f"   - Nhịp độ: {PACE_LABELS[preferences.pace]}. Mỗi ngày {low}-{high} điểm tham quan/"
		"trải nghiệm, chưa tính bữa ăn.\n"
		f"   - Mỗi ngày có 3 bữa ăn đúng giờ: ăn sáng {breakfast}, ăn trưa {lunch}, ăn tối {dinner}. "
		"Dòng bữa ăn bắt đầu bằng \"Ăn sáng\", \"Ăn trưa\" hoặc \"Ăn tối\" và gợi ý quán/món cụ thể."
		+ _flight_rules(preferences)
	)


def _flight_rules(preferences: TravelPreferences) -> str:
	rules = ""
	for day in sorted({1, preferences.num_days}):
		start, end = preferences.day_window(day)
		if (start, end) == (0, 24 * 60):
			continue
		if start >= min(end, 24 * 60):
			rules += f"\n   - Ngày {day} để trống activities vì không còn giờ nào ngoài chuyến bay."
			continue
		if start:
			rules += f"\n   - Ngày {day} chỉ xếp từ {start // 60:02d}:{start % 60:02d} vì vừa từ sân bay về, đi nhẹ."
		if end < 24 * 60:
			rules += f"\n   - Ngày {day} chỉ xếp trước {end // 60:02d}:{end % 60:02d} để kịp ra sân bay."
	return rules and f"{rules}\n   - Ngày có giới hạn giờ thì chỉ có các bữa và điểm nằm trong giờ đó."


def build_plan_prompt(
	destination: str,
	num_days: int,
	schedule_rules_text: str,
	candidates_text: str,
	tips: list[str],
	zones_text: str = "",
	country: Country = VIETNAM,
	spread_out: bool = False,
) -> str:
	parts = [
		f"Điểm đến: {destination}",
		f"Số ngày bắt buộc: {num_days} ngày (đánh số từ 1 đến {num_days}).",
		f"Nhịp độ và giờ ăn:\n{schedule_rules_text}",
	]

	if zones_text.strip():
		parts.append(f"Các khu vực:\n{zones_text}")

	if candidates_text.strip():
		parts.append(f"Danh sách địa điểm ứng viên:\n{candidates_text}")
		place_rules = [
			"Tham chiếu địa điểm bằng place_ref (ví dụ P1) từ danh sách trên.",
			"Bữa sáng chỉ chọn địa điểm ghi bữa: sáng nếu có trong danh sách.",
			"Mỗi ngày tối đa 1 địa điểm ngoài danh sách (để place_ref là null và điền tên thật vào place_name).",
		]
	else:
		place_rules = [
			"Chưa có danh sách ứng viên sẵn; hãy dùng tên địa điểm, quán ăn có thật và nổi tiếng tại điểm đến qua trường place_name (để place_ref là null).",
		]

	if tips:
		tips_block = "\n".join(f"- {tip}" for tip in tips)
		parts.append(f"Mẹo tham khảo:\n{tips_block}")

	rules = [
		f"Tạo chính xác {num_days} ngày, đánh số liên tục từ 1 đến {num_days}.",
		"Mỗi ngày (trừ ngày bị giới hạn giờ vì chuyến bay) có đủ 3 bữa (breakfast, lunch, dinner) đúng giờ đã cho và số điểm tham quan (visit) đúng nhịp độ.",
		*place_rules,
		"Không lặp lại địa điểm nào trong suốt chuyến đi.",
		"Viết tiêu đề hoạt động tự nhiên bằng tiếng Việt, không dùng tiếng Anh, không dùng AM/PM/SA/CH.",
		"Mỗi ngày chỉ đi trong một khu hoặc hai khu liền kề nhau; không chạy qua chạy lại giữa các khu xa nhau.",
		"Tiêu đề ngày (title) ghi tên khu vực tự nhiên của ngày đó (ví dụ: \"Núi Lớn + Bãi Dứa\"), KHÔNG ghi nhãn nội bộ như \"Khu A\", \"Khu B\".",
		far_rule(spread_out),
		NIGHT_RULE,
		FOOD_RULE,
		price_rule(country),
	]
	rules_block = "\n".join(f"{idx}. {rule}" for idx, rule in enumerate(rules, start=1))
	parts.append(f"Quy tắc:\n{rules_block}")
	return "\n\n".join(parts)
