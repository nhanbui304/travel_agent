from travel_agent.models.travel_preferences import PACE_STOPS, TravelPreferences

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
