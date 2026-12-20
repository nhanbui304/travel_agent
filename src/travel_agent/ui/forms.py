from datetime import date, time

import streamlit as st

from travel_agent.models.chat_schemas import PlanFill
from travel_agent.models.trip_request import TripRequest

__all__ = ["PACE_OPTIONS", "TRANSPORT_OPTIONS", "TripRequest", "apply_pending_prefill", "prefill_form", "render_trip_form"]


PACE_OPTIONS = {"relaxed": "🌿 Chill", "balanced": "🚶 Vừa phải", "packed": "⚡ Đi nhiều"}
TRANSPORT_OPTIONS = {"motorbike": "🛵 Xe máy", "car": "🚗 Ô tô", "walk": "🚶 Đi bộ"}


def prefill_form(fill: PlanFill) -> None:
	"""Queue non-empty PlanFill fields to be applied before the form renders."""
	pending: dict = {}
	if fill.destination and fill.destination.strip():
		pending["form_destination"] = fill.destination.strip()
	if fill.num_days is not None:
		pending["form_days"] = max(1, min(14, int(fill.num_days)))
	if fill.start_date and fill.start_date.strip():
		try:
			pending["form_start"] = date.fromisoformat(fill.start_date.strip())
		except ValueError:
			pass
	if fill.pace and fill.pace in PACE_OPTIONS:
		pending["form_pace"] = fill.pace
	if fill.transport and fill.transport in TRANSPORT_OPTIONS:
		pending["form_transport"] = fill.transport
	st.session_state["pending_form_fill"] = pending


def apply_pending_prefill() -> None:
	pending = st.session_state.pop("pending_form_fill", None)
	if isinstance(pending, dict):
		for key, value in pending.items():
			st.session_state[key] = value


def _ensure_form_defaults() -> None:
	if "form_destination" not in st.session_state:
		st.session_state["form_destination"] = ""
	if "form_days" not in st.session_state:
		st.session_state["form_days"] = 3
	if "form_start" not in st.session_state:
		st.session_state["form_start"] = date.today()
	if "form_pace" not in st.session_state:
		st.session_state["form_pace"] = "balanced"
	if "form_transport" not in st.session_state:
		st.session_state["form_transport"] = "motorbike"


def render_trip_form(enable_experimental: bool) -> TripRequest | None:
	"""Render the trip form; returns a request only on the submit click."""
	_ensure_form_defaults()
	apply_pending_prefill()

	with st.form("trip_form", border=True):
		destination = st.text_input(
			"Điểm đến",
			placeholder="Ví dụ: Đà Lạt, Hội An, Tokyo",
			key="form_destination",
		)
		col1, col2 = st.columns(2)
		with col1:
			num_days = st.number_input(
				"Số ngày",
				min_value=1,
				max_value=14,
				key="form_days",
			)
		with col2:
			start_date = st.date_input(
				"Ngày khởi hành",
				format="DD/MM/YYYY",
				key="form_start",
			)

		col3, col4 = st.columns(2)
		with col3:
			pace = st.radio(
				"Nhịp độ",
				options=list(PACE_OPTIONS),
				format_func=PACE_OPTIONS.get,
				horizontal=True,
				key="form_pace",
			)
		with col4:
			transport = st.selectbox(
				"Di chuyển bằng",
				options=list(TRANSPORT_OPTIONS),
				format_func=TRANSPORT_OPTIONS.get,
				key="form_transport",
			)
		with st.expander("Tùy chỉnh giờ ăn"):
			meal1, meal2, meal3 = st.columns(3)
			breakfast = meal1.time_input("Ăn sáng", value=time(7, 30), step=900)
			lunch = meal2.time_input("Ăn trưa", value=time(12, 0), step=900)
			dinner = meal3.time_input("Ăn tối", value=time(18, 30), step=900)

		include_flights = include_hotels = False
		departure_airport = ""
		adults = 2
		if enable_experimental:
			with st.expander("Tìm chuyến bay / khách sạn (thử nghiệm)"):
				include_flights = st.checkbox("Tìm chuyến bay")
				departure_airport = st.text_input(
					"Sân bay khởi hành (IATA)", placeholder="SGN"
				).strip()
				include_hotels = st.checkbox("Tìm khách sạn")
				adults = st.number_input("Số người", min_value=1, max_value=10, value=2)

		submitted = st.form_submit_button(
			"✈️ Lập kế hoạch", type="primary", use_container_width=True
		)

	if not submitted:
		return None
	return TripRequest(
		destination=destination.strip(),
		num_days=int(num_days),
		start_date=start_date,
		include_flights=include_flights,
		include_hotels=include_hotels,
		departure_airport=departure_airport,
		adults=int(adults),
		pace=pace,
		meal_times=(breakfast, lunch, dinner),
		transport=transport,
	)
