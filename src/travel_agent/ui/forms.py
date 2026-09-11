from datetime import date

import streamlit as st


def render_trip_form() -> tuple[str, int, date, bool, bool, str, int]:
	destination = st.text_input("Bạn muốn đi đâu?")
	num_days = st.number_input(
		"Bạn muốn đi bao nhiêu ngày?",
		min_value=1,
		max_value=30,
		value=7,
	)
	start_date = st.date_input("Ngày bắt đầu chuyến đi", value=date.today())
	st.subheader("Tìm kiếm bổ sung (không bắt buộc)")
	include_flights = st.checkbox("Tìm chuyến bay", value=False)
	include_hotels = st.checkbox("Tìm khách sạn", value=False)
	departure_airport = ""
	if include_flights:
		departure_airport = st.text_input(
			"Mã sân bay khởi hành (IATA)",
			placeholder="SGN",
			help="Ví dụ: HAN, SGN, DAD",
		).strip()
	adults = 2
	if include_hotels:
		adults = st.number_input("Số người ở khách sạn", min_value=1, max_value=10, value=2)
	return (
		destination,
		int(num_days),
		start_date,
		include_flights,
		include_hotels,
		departure_airport,
		int(adults),
	)
