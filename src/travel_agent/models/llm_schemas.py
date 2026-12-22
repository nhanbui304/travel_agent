from typing import Literal

from pydantic import BaseModel, Field

MealKind = Literal["breakfast", "lunch", "dinner"]


class ResearchPlace(BaseModel):
	name: str = Field(description="Tên địa điểm/quán ăn lấy đúng từ nguồn, không tự bịa.")
	kind: Literal["sight", "food", "cafe"] = Field(description="Loại địa điểm: sight, food hoặc cafe.")
	meals: list[MealKind] = Field(
		default_factory=list,
		description="Các bữa phù hợp với quán ăn (breakfast/lunch/dinner); để rỗng nếu không rõ hoặc không phải quán ăn.",
	)
	dish: str = Field(default="", description="Món đặc trưng ngắn gọn nếu là quán ăn.")
	why: str = Field(default="", description="Tối đa 1 câu ngắn vì sao đáng đi/ăn.")
	source_url: str = Field(default="", description="URL nguồn chép nguyên từ đoạn trích.")


class ResearchFindings(BaseModel):
	places: list[ResearchPlace] = Field(
		default_factory=list,
		description="Danh sách địa điểm thực tế trích từ nguồn (tối đa 30).",
	)
	tips: list[str] = Field(
		default_factory=list,
		description="Vài mẹo ngắn về thời điểm, di chuyển (tối đa 5).",
	)


class PlannedActivity(BaseModel):
	time: str = Field(description="Giờ bắt đầu định dạng 24h HH:MM.")
	kind: Literal["breakfast", "lunch", "dinner", "visit"] = Field(
		description="Loại hoạt động: breakfast, lunch, dinner hoặc visit."
	)
	title: str = Field(description="Mô tả hoạt động tự nhiên bằng tiếng Việt.")
	place_ref: str | None = Field(
		default=None,
		description="Mã địa điểm từ danh sách ứng viên (ví dụ P1), hoặc null nếu ngoài danh sách.",
	)
	place_name: str | None = Field(
		default=None,
		description="Tên địa điểm thực tế chỉ dùng khi place_ref là null.",
	)
	dish: str | None = Field(default=None, description="Món ăn gợi ý cho bữa ăn (tuỳ chọn).")
	price_min: int | None = Field(
		default=None,
		description="Giá ước tính thấp nhất mỗi người (loại tiền ghi trong yêu cầu): quán ăn/cà phê = 1 bữa thông thường, điểm tham quan = vé vào cổng người lớn; 0 nếu miễn phí, null nếu không rõ.",
	)
	price_max: int | None = Field(
		default=None,
		description="Giá ước tính cao nhất mỗi người (loại tiền ghi trong yêu cầu): quán ăn/cà phê = 1 bữa thông thường, điểm tham quan = vé vào cổng người lớn; 0 nếu miễn phí, null nếu không rõ.",
	)


class PlannedDay(BaseModel):
	day: int = Field(description="Số thứ tự ngày, bắt đầu từ 1.")
	title: str = Field(description="Tiêu đề ngắn gọn của ngày bằng tiếng Việt.")
	activities: list[PlannedActivity] = Field(description="Danh sách hoạt động trong ngày.")


class PlanDraft(BaseModel):
	days: list[PlannedDay] = Field(description="Danh sách đầy đủ các ngày của chuyến đi.")
