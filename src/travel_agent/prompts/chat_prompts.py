from travel_agent.models.itinerary import Itinerary
from travel_agent.models.trip_request import TripRequest

MAX_HISTORY_MESSAGES = 6
MAX_TRIP_SUMMARY_CHARS = 1500

INTENT_INSTRUCTIONS: list[str] = [
	"Luôn trả lời bằng tiếng Việt ngắn gọn, tự nhiên.",
	"Phân loại tin nhắn (và ảnh nếu có) vào đúng 1 trong 5 loại: plan_request, place_question, tour_schedule, place_list, other.",
	"Yêu cầu kiểu 'đi X N ngày' hoặc muốn lập lịch mới -> plan_request, điền vào plan (destination, num_days, start_date dạng YYYY-MM-DD, pace, transport nếu có).",
	"Hỏi về 1 quán ăn, quán cà phê hoặc địa điểm cụ thể -> place_question, điền vào place (name, city nếu tin nhắn nêu, category).",
	"Một lịch trình/lịch tour có ngày hoặc giờ (chữ hoặc ảnh) -> tour_schedule, điền city và đầy đủ stops[] theo thứ tự.",
	"Danh sách nhiều quán ăn/địa điểm không có khung giờ tour -> place_list, điền city và places[].",
	"Trường meals chỉ gán cho food hoặc cafe (sight để rỗng). Chỉ gắn breakfast cho món ăn sáng thực sự (phở, bún, bánh mì, xôi, bánh cuốn, cà phê sáng...); không gắn breakfast cho lẩu/nướng/nhậu.",
	"Câu chào hỏi, hỏi đáp chung hoặc yêu cầu chỉnh sửa lớn chưa hỗ trợ -> other, viết câu trả lời ngắn gọn trong reply.",
	"Không tự bịa địa điểm, giờ hoặc ngày không có trong tin nhắn/ảnh.",
]

ADVICE_INSTRUCTIONS: list[str] = [
	"Luôn viết reason ngắn gọn bằng tiếng Việt (1–2 câu).",
	"Ưu tiên khung giờ/ngày có hoạt động gần địa điểm này nhất (dựa trên khoảng cách đã tính sẵn).",
	"Với quán ăn, chọn action=replace hoặc insert vào bữa ăn khớp với món/loại bữa (ví dụ món sáng -> bữa sáng, lẩu -> bữa tối).",
	"Nếu thay thế một hoạt động có sẵn, đặt action='replace' và replace_index đúng chỉ số [i] trong tóm tắt lịch.",
	"Nếu chèn thêm hoạt động mới, đặt action='insert', replace_index=null và time định dạng HH:MM.",
	"Trả về day là số thứ tự ngày hợp lệ trong lịch trình.",
	"Ước tính price_min, price_max (VND/người) theo giá thực tế hiện nay ở Việt Nam: quán ăn/cà phê là 1 bữa thông thường, điểm tham quan là vé vào cổng người lớn; đặt 0/0 cho nơi miễn phí (bãi biển, công viên công cộng, hầu hết chùa/miếu), để null nếu không chắc chắn; không tự bịa giá vé cho nơi miễn phí.",
]


def trip_summary(request: TripRequest | None, itinerary: Itinerary | None) -> str:
	if request is None and itinerary is None:
		return "Chưa có lịch trình."
	lines: list[str] = []
	if request is not None:
		lines.append(f"Thành phố: {request.destination} · {request.num_days} ngày")
	if itinerary is not None:
		for day in itinerary.days:
			lines.append(f"Ngày {day.day_number}:")
			for idx, act in enumerate(day.activities):
				start = act.start_time.strftime("%H:%M") if act.start_time else "--:--"
				name = act.location or act.title
				lines.append(f"  [{idx}] {start} {name}")
	text = "\n".join(lines)
	if len(text) <= MAX_TRIP_SUMMARY_CHARS:
		return text
	return text[: MAX_TRIP_SUMMARY_CHARS - 1].rstrip() + "…"


def build_intent_prompt(
	message: str,
	trip_summary_text: str,
	history: list[tuple[str, str]],
	has_image: bool,
) -> str:
	recent = history[-MAX_HISTORY_MESSAGES:]
	history_block = (
		"\n".join(f"- {role}: {content}" for role, content in recent)
		if recent
		else "(chưa có lịch sử)"
	)
	image_note = (
		"Tin nhắn có đính kèm 1 ảnh. Hãy đọc nội dung ảnh (ví dụ ảnh chụp lịch tour hoặc danh sách quán)."
		if has_image
		else "Tin nhắn không có ảnh đính kèm."
	)
	return (
		f"Tóm tắt chuyến đi hiện tại:\n{trip_summary_text}\n\n"
		f"Lịch sử chat gần nhất:\n{history_block}\n\n"
		f"{image_note}\n\n"
		f"Tin nhắn mới của người dùng:\n{message or '(chỉ gửi ảnh)'}"
	)


def build_advice_prompt(
	place_line: str,
	trip_summary_text: str,
	distances: list[str],
) -> str:
	dist_block = "\n".join(f"- {line}" for line in distances) if distances else "(chưa có tọa độ trong lịch)"
	return (
		f"Địa điểm cần đánh giá:\n{place_line}\n\n"
		f"Lịch trình hiện tại:\n{trip_summary_text}\n\n"
		f"Khoảng cách từ địa điểm này tới các hoạt động trong lịch:\n{dist_block}\n\n"
		"Hãy đánh giá mức độ phù hợp (good/ok/poor) và đề xuất ngày, giờ, chèn hoặc thay thế, kèm ước tính price_min/price_max (VND/người; 0/0 nếu miễn phí, null nếu không rõ)."
	)
