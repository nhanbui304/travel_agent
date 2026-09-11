from dataclasses import replace

import streamlit as st

from travel_agent.config.settings import settings
from travel_agent.services.calendar_service import generate_ics_content
from travel_agent.services.google_calendar_service import create_google_calendar
from travel_agent.ui.forms import render_trip_form
from travel_agent.ui.session_state import initialize_session_state
from travel_agent.workflows.travel_workflow import TravelWorkflow


def _render_runtime_settings():
	with st.sidebar.expander("Cấu hình API", expanded=not settings.llm_api_key):
		st.caption("API key chỉ được dùng cho phiên chạy hiện tại và không hiển thị.")
		serpapi_api_key = st.text_input(
			"SerpAPI key",
			value=settings.serpapi_api_key,
			type="password",
			key="runtime_serpapi_api_key",
		)
		llm_api_key = st.text_input(
			"LLM API key",
			value=settings.llm_api_key,
			type="password",
			key="runtime_llm_api_key",
		)
		llm_model = st.text_input(
			"LLM model",
			value=settings.llm_model,
			key="runtime_llm_model",
		)
		llm_base_url = st.text_input(
			"LLM base URL",
			value=settings.llm_base_url,
			key="runtime_llm_base_url",
		)
	return replace(
		settings,
		serpapi_api_key=serpapi_api_key.strip(),
		llm_api_key=llm_api_key.strip(),
		llm_model=llm_model.strip(),
		llm_base_url=llm_base_url.strip(),
	)


def run_app() -> None:
	st.title("Trợ lý lập kế hoạch du lịch AI")
	st.caption("Nghiên cứu điểm đến và biến lịch trình theo giờ thành sự kiện lịch.")
	initialize_session_state()
	runtime_settings = _render_runtime_settings()

	(
		destination,
		num_days,
		start_date,
		include_flights,
		include_hotels,
		departure_airport,
		adults,
	) = render_trip_form()
	if st.button("Lập kế hoạch"):
		if not destination.strip():
			st.error("Vui lòng nhập điểm đến.")
			return
		missing_keys = []
		if not runtime_settings.serpapi_api_key:
			missing_keys.append("SerpAPI key")
		if not runtime_settings.llm_api_key:
			missing_keys.append("LLM API key")
		if missing_keys:
			st.error(
				"Vui lòng nhập trong mục Cấu hình API: "
				+ ", ".join(missing_keys)
			)
			return
		st.session_state.itinerary = None
		st.session_state.generation_error = None
		try:
			workflow = TravelWorkflow(runtime_settings)
			with st.spinner("Đang nghiên cứu và lập kế hoạch chuyến đi..."):
				st.session_state.itinerary = workflow.generate(
					destination.strip(),
					num_days,
					start_date,
					include_flights,
					include_hotels,
					departure_airport,
					adults,
				)
		except Exception as error:
			st.session_state.itinerary = None
			st.session_state.generation_error = str(error)

	if st.session_state.generation_error:
		st.error(
			"Lần chạy gần nhất không tạo được lịch trình. "
			f"Chi tiết: {st.session_state.generation_error}"
		)

	itinerary = st.session_state.itinerary
	if itinerary:
		if itinerary.flight_results:
			st.subheader("Kết quả chuyến bay")
			for flight in itinerary.flight_results:
				st.write(
					f"{flight['airline']} {flight['flight_number']}: "
					f"{flight['departure_airport']} -> {flight['arrival_airport']} "
					f"({flight['departure_time']} - {flight['arrival_time']}) | "
					f"{flight['price'] or 'Chưa có giá'}"
				)
		if itinerary.hotel_results:
			st.subheader("Kết quả khách sạn")
			for hotel in itinerary.hotel_results:
				label = f"{hotel['name']}"
				if hotel.get("rating"):
					label += f" | đánh giá {hotel['rating']}"
				if hotel.get("price_per_night"):
					label += f" | {hotel['price_per_night']} mỗi đêm"
				st.write(label)
		for day in itinerary.days:
			st.subheader(f"Ngày {day.day_number}: {day.title}")
			for activity in day.activities:
				time_label = activity.start_time.strftime("%I:%M %p") if activity.start_time else ""
				st.write(f"{time_label} {activity.title}".strip())

		col1, col2 = st.columns(2)
		with col1:
			st.download_button(
				label="Tải lịch trình (.ics)",
				data=generate_ics_content(itinerary),
				file_name="travel_itinerary.ics",
				mime="text/calendar",
			)
		with col2:
			if st.button("Thêm vào Google Calendar"):
				try:
					with st.spinner("Đang tạo lịch riêng trên Google Calendar..."):
						_, calendar_url = create_google_calendar(
							itinerary,
							calendar_name=f"{destination.strip()} Trip - {start_date}",
							start_date=start_date,
							time_zone=settings.google_calendar_timezone,
						)
					st.success("Đã tạo Google Calendar riêng.")
					st.link_button("Mở Google Calendar", calendar_url)
				except Exception as error:
					st.error(f"Không thể tạo Google Calendar: {error}")
