"""Chat message rendering and one-click add-to-itinerary button handler."""

from collections.abc import Callable
from dataclasses import fields
from datetime import time
import logging

import streamlit as st

from travel_agent.models.itinerary import Itinerary
from travel_agent.models.place import Place
from travel_agent.services.day_routing import refresh_day_routes
from travel_agent.services.routing_service import RoutingService
from travel_agent.services.trip_editor import add_place_to_day, parse_hhmm
from travel_agent.services.trip_store import TripStore
from travel_agent.models.trip_request import TripRequest

logger = logging.getLogger(__name__)
_PLACE_FIELDS = {f.name for f in fields(Place)}


def _place_from_dict(data: dict) -> Place:
	filtered = {k: v for k, v in data.items() if k in _PLACE_FIELDS}
	if "meals" not in filtered or filtered["meals"] is None:
		filtered["meals"] = []
	return Place(**filtered)


def _replace_target_matches(
	itinerary: Itinerary, day_num: int, replace_index, payload: dict
) -> bool:
	expected = payload.get("replace_title")
	if expected is None or not isinstance(replace_index, int):
		return False
	day = next((d for d in itinerary.days if d.day_number == day_num), None)
	if day is None or not (0 <= replace_index < len(day.activities)):
		return False
	return day.activities[replace_index].title == expected


def apply_payload(itinerary: Itinerary, payload: dict) -> bool:
	if (
		not isinstance(payload, dict)
		or payload.get("type") != "add_place"
		or payload.get("applied")
	):
		return False
	place_data = payload.get("place")
	if not isinstance(place_data, dict):
		return False
	place = _place_from_dict(place_data)
	day_num = int(payload["day"])
	action = str(payload.get("action") or "insert")
	start = parse_hhmm(str(payload.get("time") or "")) or time(12, 0)
	replace_index = payload.get("replace_index")
	if action == "replace" and not _replace_target_matches(itinerary, day_num, replace_index, payload):
		# The day changed since the advice (another add, a reorder): never overwrite a
		# different activity, add the place at its time instead.
		action, replace_index = "insert", None
	add_place_to_day(
		itinerary,
		place,
		day_num,
		action,
		start,
		replace_index,
		price_min=payload.get("price_min"),
		price_max=payload.get("price_max"),
	)
	payload["applied"] = True
	return True


def render_chat(
	itinerary: Itinerary | None,
	request: TripRequest | None,
	trip_id: str | None,
	trip_store: TripStore,
	routing_factory: Callable[[], RoutingService | None],
) -> None:
	st.markdown(
		"<div class='chat-panel-header'>💬 Trợ lý chuyến đi</div>",
		unsafe_allow_html=True,
	)
	messages: list[dict] = st.session_state.get("messages", [])
	with st.container(border=False, key="chat_messages"):
		# Single inner wrapper lets column-reverse on chat_messages pin scroll to bottom
		# without reversing chronological message order.
		with st.container(border=False, key="chat_messages_inner"):
			if not messages:
				st.caption(
					"Hỏi về một quán ăn, gửi ảnh lịch tour, dán danh sách quán để lưu kho, "
					"hoặc gõ “Đà Lạt 3 ngày”."
				)
			for idx, msg in enumerate(messages):
				role = msg.get("role", "assistant")
				with st.chat_message(role):
					st.markdown(msg.get("content") or "")
					payload = msg.get("payload")
					if isinstance(payload, dict) and payload.get("type") == "add_place":
						key = f"add_place_btn_{msg.get('id') or 'tmp'}_{idx}"
						if payload.get("applied"):
							st.button("✓ Đã thêm", key=key, disabled=True)
						else:
							label = f"＋ Thêm vào ngày {payload.get('day')}, {payload.get('time')}"
							if st.button(label, key=key, type="primary"):
								_handle_add_click(
									msg,
									payload,
									itinerary,
									request,
									trip_id,
									trip_store,
									routing_factory,
								)


def _handle_add_click(
	msg: dict,
	payload: dict,
	itinerary: Itinerary | None,
	request: TripRequest | None,
	trip_id: str | None,
	trip_store: TripStore,
	routing_factory: Callable[[], RoutingService | None],
) -> None:
	if itinerary is None:
		st.toast("Chưa có lịch trình để thêm.")
		return
	try:
		applied = apply_payload(itinerary, payload)
	except Exception as exc:
		logger.warning("apply_payload failed: %s", type(exc).__name__)
		st.toast("Không thêm được địa điểm vào ngày này.")
		return
	if not applied:
		return

	st.session_state.undo_snapshot = None
	day_num = int(payload["day"])
	target_day = next((d for d in itinerary.days if d.day_number == day_num), None)
	if target_day is not None:
		st.session_state.pending_selected_day = day_num
		try:
			routing = routing_factory()
			if routing is not None:
				refresh_day_routes(
					target_day,
					request.destination if request else "",
					request.transport if request else "motorbike",
					routing,
					geocode_missing=False,
				)
		except Exception as exc:
			logger.warning("chat refresh_day_routes failed: %s", type(exc).__name__)
			st.toast("Đã thêm địa điểm nhưng chưa tính lại được chặng đi.")

	if trip_id:
		try:
			trip_store.update_itinerary(trip_id, itinerary)
		except Exception:
			st.toast("Chưa lưu được lịch trình mới.")
		msg_id = msg.get("id")
		if msg_id:
			try:
				trip_store.update_message_payload(msg_id, payload)
			except Exception:
				st.toast("Chưa lưu được trạng thái nút.")

	st.rerun()
