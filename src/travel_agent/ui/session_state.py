import streamlit as st


def initialize_session_state() -> None:
	if "itinerary" not in st.session_state:
		st.session_state.itinerary = None
	if "generation_error" not in st.session_state:
		st.session_state.generation_error = None
	if "trip_id" not in st.session_state:
		st.session_state.trip_id = None
	if "loaded_trip_id" not in st.session_state:
		st.session_state.loaded_trip_id = None
