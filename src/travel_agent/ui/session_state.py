import streamlit as st


def initialize_session_state() -> None:
	if "itinerary" not in st.session_state:
		st.session_state.itinerary = None
	if "generation_error" not in st.session_state:
		st.session_state.generation_error = None
