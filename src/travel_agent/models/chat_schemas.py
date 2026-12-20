from typing import Literal

from pydantic import BaseModel, Field

MealKind = Literal["breakfast", "lunch", "dinner"]
PlaceCategory = Literal["food", "cafe", "sight"]
PaceChoice = Literal["", "relaxed", "balanced", "packed"]
TransportChoice = Literal["", "motorbike", "car", "walk"]
IntentKind = Literal["plan_request", "place_question", "tour_schedule", "place_list", "other"]


class PlanFill(BaseModel):
	destination: str = Field(default="", description="Điểm đến (thành phố/tỉnh).")
	num_days: int | None = Field(default=None, description="Số ngày chuyến đi nếu người dùng nêu rõ.")
	start_date: str = Field(default="", description="Ngày bắt đầu định dạng ISO YYYY-MM-DD nếu có.")
	pace: PaceChoice = Field(default="", description="Nhịp độ chuyến đi nếu có.")
	transport: TransportChoice = Field(default="", description="Phương tiện di chuyển chính nếu có.")


class PlaceAsk(BaseModel):
	name: str = Field(default="", description="Tên quán ăn/cà phê/địa điểm người dùng hỏi.")
	city: str = Field(default="", description="Thành phố của địa điểm nếu nêu trong tin nhắn.")
	category: PlaceCategory = Field(default="food", description="Loại địa điểm: food, cafe hoặc sight.")


class TourStop(BaseModel):
	day: int = Field(default=1, description="Số thứ tự ngày, bắt đầu từ 1.")
	time: str = Field(default="", description="Giờ HH:MM nếu có trong lịch tour.")
	name: str = Field(default="", description="Tên điểm dừng hoặc quán ăn.")
	note: str = Field(default="", description="Ghi chú ngắn kèm theo điểm dừng nếu có.")


class ListedPlace(BaseModel):
	name: str = Field(default="", description="Tên địa điểm/quán ăn.")
	category: PlaceCategory = Field(default="food", description="Loại: food, cafe hoặc sight.")
	meals: list[MealKind] = Field(
		default_factory=list,
		description="Các bữa phù hợp (chỉ cho food/cafe; breakfast chỉ khi đúng món sáng).",
	)
	dish: str = Field(default="", description="Món đặc trưng ngắn gọn nếu có.")


class ChatIntent(BaseModel):
	kind: IntentKind = Field(default="other", description="Loại ý định của tin nhắn.")
	reply: str = Field(default="", description="Câu trả lời ngắn bằng tiếng Việt khi kind là other.")
	city: str = Field(default="", description="Thành phố liên quan nếu có trong tin nhắn hoặc ảnh.")
	plan: PlanFill = Field(default_factory=PlanFill)
	place: PlaceAsk = Field(default_factory=PlaceAsk)
	stops: list[TourStop] = Field(default_factory=list)
	places: list[ListedPlace] = Field(default_factory=list)


class PlaceAdvice(BaseModel):
	fit: Literal["good", "ok", "poor"] = Field(description="Mức độ hợp với lịch hiện tại.")
	reason: str = Field(description="Lý do ngắn gọn bằng tiếng Việt.")
	day: int = Field(description="Số ngày đề xuất thêm vào (1-indexed).")
	action: Literal["insert", "replace"] = Field(description="Chèn mới (insert) hoặc thay thế (replace).")
	time: str = Field(description="Giờ đề xuất định dạng HH:MM.")
	replace_index: int | None = Field(
		default=None,
		description="Chỉ số hoạt động trong ngày cần thay nếu action là replace.",
	)
	price_min: int | None = Field(
		default=None,
		description="Giá ước tính thấp nhất mỗi người (VND): quán ăn/cà phê = 1 bữa thông thường, điểm tham quan = vé vào cổng người lớn; 0 nếu miễn phí, null nếu không rõ.",
	)
	price_max: int | None = Field(
		default=None,
		description="Giá ước tính cao nhất mỗi người (VND): quán ăn/cà phê = 1 bữa thông thường, điểm tham quan = vé vào cổng người lớn; 0 nếu miễn phí, null nếu không rõ.",
	)
