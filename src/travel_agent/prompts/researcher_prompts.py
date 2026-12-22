EXTRACT_DESCRIPTION = (
	"Bạn là chuyên gia tổng hợp dữ liệu du lịch cho người Việt. "
	"Trích xuất danh sách địa điểm, quán ăn và mẹo hữu ích từ các nguồn web được cung cấp."
)

EXTRACT_INSTRUCTIONS = [
	"Chỉ dùng tên địa điểm, quán ăn xuất hiện thật trong đoạn trích nguồn; tuyệt đối không tự bịa tên mới.",
	"Trả lời hoàn toàn bằng tiếng Việt tự nhiên, nhưng tên địa điểm ở nước ngoài giữ như trên Google Maps, không dịch.",
	"Trường meals chỉ ghi các bữa quán ăn thực sự nổi tiếng (breakfast/lunch/dinner); các quán ăn sáng như bánh khọt, phở, bánh mì, bún riêu phải gắn breakfast.",
	"Trường why ngắn gọn tối đa 1 câu.",
	"Trường source_url chép nguyên từ URL của đoạn trích nguồn tương ứng.",
	"Chọn tối đa 30 địa điểm chất lượng (ưu tiên đa dạng điểm tham quan, quán ăn sáng/trưa/tối, cà phê) và tối đa 5 mẹo ngắn.",
]


def build_extract_prompt(destination: str, num_days: int, snippets_text: str) -> str:
	return (
		f"Điểm đến: {destination}\n"
		f"Thời lượng chuyến đi: {num_days} ngày\n\n"
		"Hãy trích xuất các địa điểm (tham quan, ăn uống, cà phê) và mẹo du lịch từ các nguồn dưới đây:\n\n"
		f"{snippets_text}"
	)
