"""The chat assistant on a trip page of the web app."""

from travel_agent.models.chat_schemas import ChatIntent
from travel_agent.models.travel_preferences import PACE_STOPS
from travel_agent.services.chat_service import ChatContext, ChatResult, ChatService
from travel_agent.services.place_search import stock_catalog
from travel_agent.services.plan_edit import free_for
from travel_agent.services.trip_edits import EditOpError, day_to_dict, replan_single_day

NEW_TRIP = "Mình chỉ giúp được với chuyến đang mở. Muốn lập chuyến mới, bạn về trang chủ và điền điểm đến nhé."
TOUR = "Muốn tạo chuyến từ lịch tour, bạn về trang chủ, phần “Đã có lịch từ công ty tour?”, rồi gửi ảnh hoặc dán chữ nhé."


# One day needs far fewer places to choose from than a whole trip.
ENOUGH_FOR_A_DAY = 5


class WebChatService(ChatService):
	def answer(self, text: str, ctx: ChatContext) -> ChatResult:
		"""Raises when the AI cannot answer, so nothing is kept and the person can send it again."""
		self._search_in(ctx)
		result = self._handle_inner(text, None, ctx)
		return ChatResult(NEW_TRIP) if result.form_fill else result

	def _search_in(self, ctx: ChatContext) -> None:
		if self.maps is not None and ctx.request is not None:
			self.maps.country = ctx.request.country

	def suggest_day(self, number: int, ctx: ChatContext) -> ChatResult:
		"""Propose stops for what is still free of one day. Raises when the AI cannot answer."""
		self._search_in(ctx)
		maps = self.maps if self._maps_ready() else None
		day = next(day for day in ctx.itinerary.days if day.day_number == number)
		own = [
			f"{stop.start_time:%H:%M} {stop.location or stop.title}" if stop.start_time else stop.location or stop.title
			for stop in day.activities
		]
		try:
			planned = replan_single_day(
				number,
				"gợi ý lịch cho ngày này",
				ctx.request,
				ctx.itinerary,
				llm=self.llm,
				places_store=self.places_store,
				maps=maps,
				config=self.config,
				catalog=stock_catalog(self.places_store, maps, ctx.request.destination, ENOUGH_FOR_A_DAY),
				keep=own,
			)
		except EditOpError:
			return ChatResult(f"Mình chưa xếp được ngày {number}, bạn bấm gợi ý lại nhé.")
		# A meal without a place says nothing new.
		stops = free_for(ctx.itinerary, number, [stop for stop in planned.activities if stop.location])
		room = PACE_STOPS.get(ctx.request.pace, PACE_STOPS["balanced"])[1] - sum(not stop.is_meal for stop in day.activities)
		visits = [stop for stop in stops if not stop.is_meal][: max(0, room)]
		planned.activities = [stop for stop in stops if stop.is_meal or stop in visits]
		if not planned.activities:
			return ChatResult(f"Mình chưa tìm được gì hợp để thêm vào ngày {number}.")
		op = {
			"op": "fill_day",
			"day": number,
			"planned_day": day_to_dict(planned),
			"preview_stops": [f"{stop.start_time:%H:%M} {stop.location}" for stop in planned.activities],
		}
		kept = ", giữ nguyên các điểm bạn đã có" if own else ""
		return ChatResult(
			f"Mình gợi ý cho ngày {number} như sau{kept}. Bấm Áp dụng để đưa vào lịch:",
			{"type": "edit_trip", "ops": [op], "labels": [f"Thêm vào ngày {number}"]},
		)

	def _handle_tour_schedule(self, intent: ChatIntent, ctx: ChatContext) -> ChatResult:
		return ChatResult(TOUR)
