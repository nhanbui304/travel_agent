from typing import Literal

from pydantic import BaseModel, Field

MealKind = Literal["breakfast", "lunch", "dinner"]
PlaceCategory = Literal["food", "cafe", "sight"]
PaceChoice = Literal["", "relaxed", "balanced", "packed"]
TransportChoice = Literal["", "motorbike", "car", "walk"]
IntentKind = Literal[
	"plan_request",
	"place_question",
	"tour_schedule",
	"place_list",
	"find_places",
	"edit_trip",
	"other",
	"off_topic",
]
EditOpKind = Literal["remove", "move", "retime", "replace", "add", "replan_day"]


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


class PlaceFind(BaseModel):
	query: str = Field(
		default="",
		description="Từ khoá tìm trên Google Maps: món hoặc loại nơi, kèm khu vực nếu có, ví dụ 'quán gà nướng gần Bãi Sau'. Không ghi tên thành phố.",
	)
	city: str = Field(default="", description="Chỉ điền khi muốn tìm ở thành phố khác với thành phố của lịch đang mở.")
	category: PlaceCategory = Field(default="food", description="Loại nơi cần tìm: food, cafe hoặc sight.")
	anything: bool = Field(
		default=False,
		description=(
			"true khi quán ăn, quán cà phê hoặc chỗ chơi nào cũng được, chỉ cần ngon, đẹp, nổi tiếng, bình dân, đặc sản, dân địa phương hay ghé... "
			"(ví dụ 'đi đâu chơi', 'quán nào ngon', 'người ở đây hay ăn ở đâu'). "
			"false khi nêu món, loại nơi hoặc khu vực cụ thể ('gà nướng', 'hải sản', 'chợ', 'chùa', 'gần Bãi Sau')."
		),
	)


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


class TripEditOp(BaseModel):
	op: EditOpKind = Field(
		description="Loại thao tác chỉnh sửa: remove (bỏ điểm), move (dời sang ngày khác), retime (đổi giờ), replace (thay bằng địa điểm khác), add (thêm điểm mới) hoặc replan_day (làm lại cả ngày)."
	)
	day: int = Field(description="Số thứ tự ngày cần chỉnh sửa, bắt đầu từ 1.")
	index: int | None = Field(
		default=None,
		description="Chỉ số [i] của điểm dừng trong ngày (0-indexed) theo tóm tắt lịch.",
	)
	place_name: str = Field(
		default="",
		description="Tên điểm dừng hoặc quán cần bỏ/dời/đổi giờ/thay thế để đối chiếu với lịch hiện tại.",
	)
	to_day: int | None = Field(
		default=None,
		description="Số thứ tự ngày đích (1-indexed) khi op là move.",
	)
	time: str = Field(
		default="",
		description="Giờ định dạng 24h HH:MM khi op là retime (bắt buộc), move hoặc add (tuỳ chọn).",
	)
	query: str = Field(
		default="",
		description="Từ khoá tìm địa điểm/quán ăn mới trên Google Maps tại điểm đến khi op là replace hoặc add.",
	)
	category: PlaceCategory | None = Field(
		default=None,
		description="Loại địa điểm mới (food, cafe hoặc sight) khi op là replace hoặc add nếu xác định rõ.",
	)
	instruction: str = Field(
		default="",
		description="Yêu cầu làm lại ngày (ví dụ: 'nhẹ nhàng hơn', 'ở khu Bãi Sau') khi op là replan_day.",
	)


class StopPriceEstimate(BaseModel):
	op_index: int = Field(description="Chỉ số mục trong danh sách địa điểm cần ước tính giá.")
	price_min: int | None = Field(
		default=None,
		description="Giá ước tính thấp nhất mỗi người (loại tiền ghi trong yêu cầu): quán ăn/cà phê = 1 bữa thông thường, điểm tham quan = vé vào cổng người lớn; 0 nếu miễn phí, null nếu không rõ.",
	)
	price_max: int | None = Field(
		default=None,
		description="Giá ước tính cao nhất mỗi người (loại tiền ghi trong yêu cầu): quán ăn/cà phê = 1 bữa thông thường, điểm tham quan = vé vào cổng người lớn; 0 nếu miễn phí, null nếu không rõ.",
	)


class StopPriceEstimates(BaseModel):
	items: list[StopPriceEstimate] = Field(
		default_factory=list,
		description="Danh sách ước tính giá cho từng điểm dừng thêm hoặc thay thế.",
	)


class ChatIntent(BaseModel):
	kind: IntentKind = Field(default="other", description="Loại ý định của tin nhắn.")
	reply: str = Field(
		default="",
		description="Câu trả lời ngắn bằng tiếng Việt khi kind là other hoặc lời dẫn/làm rõ ngắn khi kind là edit_trip.",
	)
	city: str = Field(default="", description="Thành phố liên quan nếu có trong tin nhắn hoặc ảnh.")
	plan: PlanFill = Field(default_factory=PlanFill)
	place: PlaceAsk = Field(default_factory=PlaceAsk)
	find: PlaceFind = Field(default_factory=PlaceFind)
	stops: list[TourStop] = Field(default_factory=list)
	places: list[ListedPlace] = Field(default_factory=list)
	ops: list[TripEditOp] = Field(
		default_factory=list,
		description="Danh sách thao tác chỉnh sửa lịch trình đang mở khi kind là edit_trip.",
	)


class PlaceAnswer(BaseModel):
	answer: str = Field(description="Câu trả lời ngắn bằng tiếng Việt cho câu hỏi về địa điểm đã có trong lịch.")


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
		description="Giá ước tính thấp nhất mỗi người (loại tiền ghi trong yêu cầu): quán ăn/cà phê = 1 bữa thông thường, điểm tham quan = vé vào cổng người lớn; 0 nếu miễn phí, null nếu không rõ.",
	)
	price_max: int | None = Field(
		default=None,
		description="Giá ước tính cao nhất mỗi người (loại tiền ghi trong yêu cầu): quán ăn/cà phê = 1 bữa thông thường, điểm tham quan = vé vào cổng người lớn; 0 nếu miễn phí, null nếu không rõ.",
	)


class PictureEditOp(BaseModel):
	op: str = Field(
		default="",
		description="Chỉ dùng một trong ba thao tác: move (dời sang ngày khác), retime (đổi giờ) hoặc remove (bỏ điểm, chỉ khi người dùng yêu cầu trong câu hỏi).",
	)
	day: int = Field(description="Số thứ tự ngày hiện tại của điểm dừng trong lịch (bắt đầu từ 1).")
	index: int | None = Field(
		default=None,
		description="Chỉ số [i] của điểm dừng trong ngày (0-indexed) theo tóm tắt lịch.",
	)
	place_name: str = Field(default="", description="Tên điểm dừng để đối chiếu với lịch hiện tại.")
	to_day: int | None = Field(default=None, description="Số thứ tự ngày đích (1-indexed) khi op là move.")
	time: str = Field(default="", description="Giờ 24h HH:MM khi op là retime (bắt buộc) hoặc move (tuỳ chọn).")


class PictureAdd(BaseModel):
	number: int = Field(description="Số thứ tự điểm trong danh sách đọc từ ảnh (bắt đầu từ 1).")
	day: int | None = Field(default=None, description="Số ngày phù hợp trong lịch đang mở (bắt đầu từ 1).")
	reason: str = Field(default="", description="Một câu ngắn gọn bằng tiếng Việt giải thích vì sao đáng thêm.")


class PictureComparison(BaseModel):
	reply: str = Field(
		default="",
		description="Tối đa 4 câu nhận xét ngắn gọn bằng tiếng Việt tự nhiên, không chào hỏi, chỉ dựa trên dữ liệu đã cho, không nói rằng đã sửa lịch.",
	)
	keep_order: bool = Field(
		default=False,
		description="Chỉ đặt true khi người dùng yêu cầu cụ thể không hợp với thứ tự sắp lại (ví dụ chỉ muốn đổi giờ một điểm hoặc muốn giữ nguyên thứ tự hiện tại).",
	)
	ops: list[PictureEditOp] = Field(
		default_factory=list,
		description="Tối đa 6 thao tác move, retime hoặc remove lên các điểm không cố định trong lịch đang mở.",
	)
	adds: list[PictureAdd] = Field(
		default_factory=list,
		description="Tối đa 6 điểm đáng thêm từ danh sách đọc từ ảnh (không chọn điểm đã có trong lịch).",
	)
