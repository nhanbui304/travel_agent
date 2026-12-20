from dataclasses import dataclass, field
from datetime import date, time

import streamlit as st


@dataclass
class TripRequest:
	destination: str
	num_days: int
	start_date: date
	include_flights: bool = False
	include_hotels: bool = False
	departure_airport: str = ""
	adults: int = 2
	pace: str = "balanced"
	meal_times: tuple[time, time, time] = field(
		default_factory=lambda: (time(7, 30), time(12, 0), time(18, 30))
	)
	transport: str = "motorbike"


PACE_OPTIONS = {"relaxed": "🌿 Chill", "balanced": "🚶 Vừa phải", "packed": "⚡ Đi nhiều"}
TRANSPORT_OPTIONS = {"motorbike": "🛵 Xe máy", "car": "🚗 Ô tô", "walk": "🚶 Đi bộ"}


def render_trip_form(enable_experimental: bool) -> TripRequest | None:
	"""Render the trip form; returns a request only on the submit click."""
	with st.form("trip_form", border=True):
		destination = st.text_input(
			"Bạn muốn đi đâu?", placeholder="Ví dụ: Đà Lạt, Hội An, Tokyo"
		)
		col1, col2 = st.columns(2)
		with col1:
			num_days = st.number_input("Số ngày", min_value=1, max_value=14, value=3)
		with col2:
			start_date = st.date_input("Ngày khởi hành", value=date.today(), format="DD/MM/YYYY")

		col3, col4 = st.columns(2)
		with col3:
			pace = st.radio(
				"Nhịp độ",
				options=list(PACE_OPTIONS),
				index=1,
				format_func=PACE_OPTIONS.get,
				horizontal=True,
			)
		with col4:
			transport = st.selectbox(
				"Di chuyển bằng",
				options=list(TRANSPORT_OPTIONS),
				format_func=TRANSPORT_OPTIONS.get,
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
