"""Chat message rendering and one-click add-to-itinerary button handler."""

from collections.abc import Callable
from copy import deepcopy
from datetime import time
import html
import logging

import streamlit as st

from travel_agent.models.itinerary import Itinerary
from travel_agent.services.day_routing import refresh_day_routes
from travel_agent.services.routing_service import RoutingService
from travel_agent.services.trip_editor import add_place_to_day, parse_hhmm
from travel_agent.services.trip_edits import apply_edit_payload, place_from_dict
from travel_agent.services.trip_store import TripStore
from travel_agent.models.trip_request import TripRequest

logger = logging.getLogger(__name__)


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
	place = place_from_dict(place_data)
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
	*,
	on_close: Callable[[], None] | None = None,
) -> None:
	with st.container(key="chat_header"):
		title_col, close_col = st.columns([1, 0.22], vertical_alignment="center")
		with title_col:
			st.markdown(
				"<div class='chat-panel-header'>Trợ lý chuyến đi</div>",
				unsafe_allow_html=True,
			)
		with close_col:
			st.button(
				"✕",
				key="chat_close_btn",
				help="Đóng trợ lý",
				on_click=on_close if on_close is not None else (lambda: st.session_state.__setitem__("chat_open", False)),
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
					elif isinstance(payload, dict) and payload.get("type") == "edit_trip":
						_render_edit_preview_card(
							msg,
							payload,
							idx,
							itinerary,
							request,
							trip_id,
							trip_store,
							routing_factory,
						)


def _render_edit_preview_card(
	msg: dict,
	payload: dict,
	idx: int,
	itinerary: Itinerary | None,
	request: TripRequest | None,
	trip_id: str | None,
	trip_store: TripStore,
	routing_factory: Callable[[], RoutingService | None],
) -> None:
	labels = payload.get("labels") or []
	ops = payload.get("ops") or []
	rows_html: list[str] = []
	for op_idx, label in enumerate(labels):
		rows_html.append(f"<div class='chat-edit-item'>{html.escape(str(label))}</div>")
		if op_idx < len(ops) and isinstance(ops[op_idx], dict):
			preview_stops = ops[op_idx].get("preview_stops")
			if isinstance(preview_stops, list) and preview_stops:
				stop_items = "".join(
					f"<li>{html.escape(str(s))}</li>" for s in preview_stops
				)
				rows_html.append(f"<ul class='chat-edit-stops'>{stop_items}</ul>")
	if rows_html:
		st.markdown(
			f"<div class='chat-edit-card'>{''.join(rows_html)}</div>",
			unsafe_allow_html=True,
		)

	edit_id = str(payload.get("edit_id") or msg.get("id") or f"tmp-{idx}")
	errors = st.session_state.get("chat_edit_errors") or {}
	if edit_id in errors:
		st.error(errors[edit_id])

	status = str(payload.get("status") or ("applied" if payload.get("applied") else "pending"))
	key_base = f"edit_trip_{msg.get('id') or 'tmp'}_{idx}"
	if payload.get("applied") or status == "applied":
		st.button("✓ Đã áp dụng", key=f"{key_base}_done", disabled=True)
		return
	if status == "dismissed":
		st.caption("Đã bỏ qua đề xuất này.")
		return

	col_apply, col_skip = st.columns(2)
	with col_apply:
		if st.button("Áp dụng", key=f"{key_base}_apply", type="primary", use_container_width=True):
			_handle_apply_edit_click(
				msg,
				payload,
				edit_id,
				itinerary,
				request,
				trip_id,
				trip_store,
				routing_factory,
			)
	with col_skip:
		if st.button("Bỏ qua", key=f"{key_base}_skip", use_container_width=True):
			_handle_dismiss_edit_click(msg, payload, edit_id, trip_store)


def _handle_apply_edit_click(
	msg: dict,
	payload: dict,
	edit_id: str,
	itinerary: Itinerary | None,
	request: TripRequest | None,
	trip_id: str | None,
	trip_store: TripStore,
	routing_factory: Callable[[], RoutingService | None],
) -> None:
	if itinerary is None or request is None:
		st.toast("Chưa có lịch trình để áp dụng thay đổi.")
		return
	applied_ids: set[str] = st.session_state.setdefault("applied_edit_ids", set())
	prev_itinerary = deepcopy(itinerary)
	prev_day = st.session_state.get("selected_day")
	result = apply_edit_payload(
		itinerary,
		request,
		payload,
		routing_factory=routing_factory,
		handled_edit_ids=applied_ids,
		mark_applied=False,
	)
	if result.skipped:
		return
	if not result.ok or result.itinerary is None:
		err = result.error or "Không áp dụng được thay đổi."
		st.session_state.setdefault("chat_edit_errors", {})[edit_id] = err
		st.toast(err)
		st.rerun()
		return

	if trip_id:
		try:
			trip_store.update_itinerary(trip_id, result.itinerary)
		except Exception:
			st.toast("Chưa lưu được lịch trình mới.")
			return

	st.session_state.itinerary = result.itinerary
	st.session_state.board_search_result = None
	st.session_state.undo_snapshot = {
		"trip_id": trip_id,
		"message": result.summary or "Đã cập nhật lịch trình",
		"itinerary": prev_itinerary,
		"selected_day": prev_day,
	}
	if result.touched_days:
		st.session_state.pending_selected_day = result.touched_days[0]

	payload["applied"] = True
	payload["status"] = "applied"
	applied_ids.add(edit_id)
	errors = st.session_state.get("chat_edit_errors")
	if isinstance(errors, dict):
		errors.pop(edit_id, None)

	msg_id = msg.get("id")
	if trip_id and msg_id:
		try:
			trip_store.update_message_payload(msg_id, payload)
		except Exception:
			st.toast("Chưa lưu được trạng thái đề xuất.")

	change_count = len(payload.get("ops") or []) or 1
	confirm_text = f"Đã áp dụng {change_count} thay đổi."
	confirm_msg: dict = {"id": None, "role": "assistant", "content": confirm_text, "payload": None}
	if trip_id:
		try:
			confirm_msg["id"] = trip_store.add_message(trip_id, "assistant", confirm_text, payload=None)
		except Exception:
			logger.warning("add_message confirm failed")
	st.session_state.setdefault("messages", []).append(confirm_msg)

	if result.routing_failed:
		st.toast("Đã áp dụng thay đổi nhưng chưa tính lại được chặng đi.")
	st.rerun()


def _handle_dismiss_edit_click(
	msg: dict,
	payload: dict,
	edit_id: str,
	trip_store: TripStore,
) -> None:
	payload["status"] = "dismissed"
	errors = st.session_state.get("chat_edit_errors")
	if isinstance(errors, dict):
		errors.pop(edit_id, None)
	msg_id = msg.get("id")
	if msg_id:
		try:
			trip_store.update_message_payload(msg_id, payload)
		except Exception:
			st.toast("Chưa lưu được trạng thái đề xuất.")
	st.rerun()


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
