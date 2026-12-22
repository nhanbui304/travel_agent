"""The chat assistant on a trip page of the web app."""

from travel_agent.models.chat_schemas import ChatIntent
from travel_agent.services.chat_service import ChatContext, ChatResult, ChatService

NEW_TRIP = "Mình chỉ giúp được với chuyến đang mở. Muốn lập chuyến mới, bạn về trang chủ và điền điểm đến nhé."
TOUR = "Muốn tạo chuyến từ lịch tour, bạn về trang chủ, phần “Đã có lịch từ công ty tour?”, rồi gửi ảnh hoặc dán chữ nhé."


class WebChatService(ChatService):
	def answer(self, text: str, ctx: ChatContext) -> ChatResult:
		"""Raises when the AI cannot answer, so nothing is kept and the person can send it again."""
		if self.maps is not None and ctx.request is not None:
			self.maps.country = ctx.request.country
		result = self._handle_inner(text, None, ctx)
		return ChatResult(NEW_TRIP) if result.form_fill else result

	def _handle_tour_schedule(self, intent: ChatIntent, ctx: ChatContext) -> ChatResult:
		return ChatResult(TOUR)
