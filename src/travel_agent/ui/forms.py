from dataclasses import dataclass
from datetime import date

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
	)
