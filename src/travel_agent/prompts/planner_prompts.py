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
2. Mỗi ngày có 3-5 hoạt động cụ thể về tham quan, văn hóa, thiên nhiên hoặc ẩm thực.
3. Mỗi hoạt động là một dòng bắt đầu bằng giờ dạng 24h, ví dụ "08:00 Tham quan ..." hoặc
   "14:30 Ăn trưa ...". Không viết SA/CH/AM/PM, không thêm nhãn viết hoa trước nội dung.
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
Mỗi ngày có 3-5 hoạt động cụ thể. Mỗi hoạt động bắt đầu bằng giờ 24h (ví dụ "08:00") và viết bằng tiếng Việt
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
- Mỗi hoạt động nằm trên một dòng, bắt đầu bằng giờ dạng 24h như "08:00" hoặc "14:30".
- Bỏ SA/CH/AM/PM, đổi sang giờ 24h tương ứng.
- Bỏ các dòng URL, Lưu ý, Ghi chú và link localhost.
- Giữ đúng các heading "### Ngày N: ..." và chỉ trả về lịch trình cuối cùng.

Lịch trình cần biên tập:
{itinerary}
""".strip()
