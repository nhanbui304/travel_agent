from travel_agent.models.travel_preferences import PACE_STOPS, TravelPreferences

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

PLANNER_INSTRUCTIONS = [
	"Viết tiêu đề hoạt động tự nhiên bằng tiếng Việt, không dùng tiếng Anh, không dùng AM/PM/SA/CH (chỉ giờ 24h HH:MM).",
	"Tạo đúng số ngày yêu cầu, đánh số từ 1 đến hết.",
	"Mỗi ngày có đủ 3 bữa ăn (breakfast, lunch, dinner) đúng giờ người dùng chọn và số điểm tham quan (visit) nằm trong nhịp độ.",
	"Ưu tiên chọn địa điểm bằng place_ref từ danh sách ứng viên; không lặp địa điểm trong toàn chuyến đi.",
	"Nếu có ứng viên ghi bữa: sáng thì bữa sáng bắt buộc dùng ứng viên đó.",
	"Mỗi ngày chỉ đi trong một khu hoặc hai khu liền kề nhau; đặt tiêu đề ngày (title) theo tên khu vực tự nhiên (ví dụ: \"Bãi Trước và Bạch Dinh\"), KHÔNG ghi mã \"Khu A\", \"Khu B\" vào tiêu đề.",
	"Không tự ý thêm địa điểm xa trung tâm (> 15 km) trừ khi yêu cầu người dùng nêu rõ tên địa điểm đó; nếu đi điểm xa thì bữa ăn cùng buổi phải ở cùng khu hoặc khu gần nhất.",
	"Ước tính price_min, price_max (VND/người) theo giá thực tế hiện nay ở Việt Nam: quán ăn/cà phê là 1 bữa thông thường, điểm tham quan là vé vào cổng người lớn; đặt 0/0 cho nơi miễn phí (bãi biển, công viên công cộng, hầu hết chùa/miếu), để null nếu không chắc chắn; không tự bịa giá vé cho nơi miễn phí.",
]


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


def build_plan_prompt(
	destination: str,
	num_days: int,
	schedule_rules_text: str,
	candidates_text: str,
	tips: list[str],
	zones_text: str = "",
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
		"Mỗi ngày có đủ 3 bữa (breakfast, lunch, dinner) đúng giờ đã cho và số điểm tham quan (visit) đúng nhịp độ.",
		*place_rules,
		"Không lặp lại địa điểm nào trong suốt chuyến đi.",
		"Viết tiêu đề hoạt động tự nhiên bằng tiếng Việt, không dùng tiếng Anh, không dùng AM/PM/SA/CH.",
		"Mỗi ngày chỉ đi trong một khu hoặc hai khu liền kề nhau; không chạy qua chạy lại giữa các khu xa nhau.",
		"Tiêu đề ngày (title) ghi tên khu vực tự nhiên của ngày đó (ví dụ: \"Núi Lớn + Bãi Dứa\"), KHÔNG ghi nhãn nội bộ như \"Khu A\", \"Khu B\".",
		"Không tự ý đưa điểm xa trung tâm (> 15 km) vào lịch trừ khi yêu cầu người dùng nêu rõ tên điểm đó; nếu có đi điểm xa, bữa ăn cùng buổi phải chọn ở cùng khu hoặc khu gần nhất với điểm xa đó.",
		"Điền price_min và price_max (VND/người) theo giá thực tế hiện nay ở Việt Nam: bữa ăn/cà phê là chi phí 1 bữa thông thường, điểm tham quan (visit) là vé vào cổng người lớn. Nơi miễn phí (bãi biển, công viên công cộng, hầu hết chùa/miếu) đặt price_min=0, price_max=0 — không tự bịa tiền vé cho nơi miễn phí. Nếu không chắc chắn thì để null.",
	]
	rules_block = "\n".join(f"{idx}. {rule}" for idx, rule in enumerate(rules, start=1))
	parts.append(f"Quy tắc:\n{rules_block}")
	return "\n\n".join(parts)
