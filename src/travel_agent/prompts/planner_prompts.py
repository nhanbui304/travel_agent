PLANNER_REQUEST = """
Bạn là chuyên gia lập lịch trình du lịch cho người dùng Việt Nam.

Điểm đến: {destination}
Số ngày người dùng yêu cầu: {num_days} ngày
Kết quả nghiên cứu:
{research_results}

Yêu cầu bắt buộc:
1. Viết toàn bộ lịch trình bằng tiếng Việt.
2. Tạo chính xác {num_days} ngày, từ "### Ngày 1: ..." đến "### Ngày {num_days}: ...".
3. Không kết thúc sớm, không tự biến ngày 5 thành ngày về nếu người dùng không yêu cầu.
4. Mỗi ngày phải có 3-5 hoạt động cụ thể tại điểm đến, ưu tiên điểm tham quan,
	trải nghiệm văn hóa, thiên nhiên, ẩm thực hoặc hoạt động địa phương có trong kết quả nghiên cứu.
5. Không dùng các hoạt động chung chung để lấp chỗ như "thư giãn ở khách sạn",
	"đọc sách", "nghỉ tại hồ bơi" trừ khi đó là sở thích người dùng hoặc là điểm nổi bật được nghiên cứu.
6. Gom các địa điểm gần nhau trong cùng ngày để lịch trình khả thi; tránh lặp lại địa điểm.
7. Mỗi hoạt động có giờ cụ thể trên một dòng, không dùng bullet bắt buộc:
	"08:00 SA Tham quan ..." hoặc "02:00 CH Trải nghiệm ...".
8. Chỉ sử dụng thông tin có trong nghiên cứu; nếu thiếu dữ kiện thì ghi rõ cần kiểm tra lại,
	không bịa giá, giờ mở cửa hoặc tình trạng đặt chỗ.
9. Với mỗi hoạt động, giữ URL nguồn ở cuối dòng nếu kết quả nghiên cứu có URL.
10. Ưu tiên nội dung đã trích xuất từ các trang nguồn; xem snippet của công cụ tìm kiếm
	chỉ là dữ liệu tham khảo bổ sung.
11. Chỉ xuất lịch trình cuối cùng. Không viết nhận xét trong ngoặc, không tự phê bình,
	không viết "Sửa lại", không ghi các bước suy nghĩ, và không đưa địa điểm ngoài {destination}.
""".strip()


PLANNER_REPAIR_REQUEST = """
Lịch trình trước đó chưa đáp ứng đúng số ngày. Hãy viết lại toàn bộ lịch trình bằng tiếng Việt.
Điểm đến: {destination}
Số ngày bắt buộc: {num_days}
Các ngày còn thiếu: {missing_days}

Tạo chính xác các heading từ "### Ngày 1:" đến "### Ngày {num_days}:".
Mỗi ngày có 3-5 điểm tham quan/trải nghiệm cụ thể dựa trên nghiên cứu bên dưới.
Không thêm ngày về nếu chưa được yêu cầu và không dùng hoạt động nghỉ chung chung để lấp lịch.
Chỉ trả về lịch trình cuối cùng, không kèm nhận xét, phần tự sửa, hay giải thích trong ngoặc.

Nghiên cứu:
{research_results}
""".strip()
